"""Interactive build: find the game and tools, remember the answers, run every step."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import os
import platform
import plistlib
import re
import shlex
import shutil
import subprocess
import tarfile

from .common import (APP_VERSION, BUILD_FOLDER, BUILD_NUMBER, PACK_FOLDER, REPO,
                     RESOURCE_REVISION, UNITY_VERSION, read_json, write_json)
from .games import SILKSONG, by_key, detect

STEAM_COMMON = Path.home() / 'Library/Application Support/Steam/steamapps/common'
UNITY_EDITORS = Path('/Applications/Unity/Hub/Editor')
# The standalone Unity CLI; Unity Hub 4 no longer installs Editors from its headless command line.
UNITY_CLI = Path.home() / '.unity/bin/unity'
UNITY_CLI_SETUP = 'curl -fsSL https://unity.com/install.sh | bash'
INPUT_SYSTEM = '1.14.2'
INPUT_SYSTEM_URL = ('https://download.packages.unity.com/com.unity.inputsystem/-/'
                    f'com.unity.inputsystem-{INPUT_SYSTEM}.tgz')
INPUT_SYSTEM_SHA256 = '875008478396009708fdcd333d8b3108097a575652e36e9f3ecde66e0af21f26'
CONFIG = BUILD_FOLDER / 'config.json'
FINGERPRINT = 'fingerprint.json'
BUNDLE_ID = re.compile(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')
FREE_SPACE_GB = 25


class Prompt:
    def __init__(self, assume_yes):
        self.yes = assume_yes

    def text(self, question, default=None, check=None):
        while True:
            if self.yes:
                if default is None:
                    raise ValueError(f'Nothing remembered for "{question}"; run once without --yes')
                answer = default
            else:
                suffix = f' [{default}]' if default else ''
                answer = input(f'{question}{suffix}: ').strip() or (default or '')
            try:
                if not answer:
                    raise ValueError('An answer is needed')
                return check(answer) if check else answer
            except ValueError as ex:
                if self.yes:
                    raise
                print(f'  {ex}')

    def confirm(self, question, default=True):
        if self.yes:
            return default
        while True:
            answer = input(f'{question} [{"Y/n" if default else "y/N"}]: ').strip().lower()
            if not answer:
                return default
            if answer in ('y', 'yes'):
                return True
            if answer in ('n', 'no'):
                return False


def heading(text):
    print(f'\n== {text} ==', flush=True)


def dropped_path(text):
    """Terminal pastes a dragged item as a quoted or backslash-escaped path."""
    text = text.strip()
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = [text]
    path = Path(' '.join(parts)).expanduser()
    if not path.exists():
        raise ValueError(f'Not found: {path}')
    return path.resolve()


def enclosing_app(path):
    for candidate in (path, *path.parents):
        if candidate.suffix == '.app':
            return candidate
    raise ValueError(f'Not inside an .app: {path}')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def macho_archs(binary):
    names = {0x01000007: 'x86_64', 0x0100000C: 'arm64'}
    with open(binary, 'rb') as stream:
        head = stream.read(4096)
    magic = int.from_bytes(head[:4], 'big')
    if magic in (0xCAFEBABE, 0xCAFEBABF):
        size = 20 if magic == 0xCAFEBABE else 32
        count = int.from_bytes(head[4:8], 'big')
        types = [int.from_bytes(head[8 + i * size:12 + i * size], 'big') for i in range(count)]
    elif magic == 0xCFFAEDFE:
        types = [int.from_bytes(head[4:8], 'little')]
    else:
        types = []
    return {names[t] for t in types if t in names}


# --- Game -------------------------------------------------------------------

def game_info(app, profile=SILKSONG):
    plist = app / 'Contents/Info.plist'
    data = app / 'Contents/Resources/Data'
    if not plist.is_file() or not (data / 'app.info').is_file():
        raise ValueError(f'Not a complete macOS game app: {app}')
    try:
        game = detect(data)
    except ValueError:
        game = None
    if game is not profile:
        raise ValueError(f'This is not {profile.app_names["en"]}: {app}')
    needed = ['globalgamemanagers'] + (['StreamingAssets/aa/catalog.bin'] if profile.addressables else [])
    if not all((data / name).is_file() for name in needed):
        raise ValueError(f'Not a complete macOS game app: {app}')
    info = plistlib.loads(plist.read_bytes())
    match = re.search(r'Unity Player version (\S+) \((\w+)\)', info.get('CFBundleGetInfoString', ''))
    if not match:
        raise ValueError(f'Cannot read the Unity version of {app}')
    metadata = data / 'StreamingAssets/BuildMetadata.json'
    return dict(version=info.get('CFBundleShortVersionString', '?'), unity=match[1], changeset=match[2],
                metadata=metadata.read_text() if metadata.is_file() else '')


def check_game(profile):
    def check(text):
        app = enclosing_app(dropped_path(text))
        game_info(app, profile)
        return app
    return check


def game_settings(config, profile):
    """Answers that belong to one game. Silksong keeps the top-level keys of
    earlier configs; other games have their own section."""
    return config if profile is SILKSONG else config.setdefault(profile.key, {})


def choose_game(prompt, config, profile=SILKSONG):
    settings = game_settings(config, profile)
    remembered = Path(settings['game_app']) if settings.get('game_app') else None
    steam = STEAM_COMMON / profile.steam_app
    app = next((c for c in (remembered, steam) if c and c.is_dir()), None)
    while True:
        if app is None:
            app = prompt.text(f'Drag "{steam.name}" (in Steam: Manage > Browse local files) '
                              'into this window, then press Return', check=check_game(profile))
        try:
            info = game_info(app, profile)
        except ValueError as ex:
            if prompt.yes:
                raise
            print(f'  {ex}')
            app = None
            continue
        print(f'Game: {app}\n  version {info["version"]}, made with Unity {info["unity"]}')
        if prompt.confirm('Use this game?'):
            break
        app = None
    tested = profile.tested_version
    if info['unity'] != UNITY_VERSION:
        raise ValueError(f'This game release uses Unity {info["unity"]}, but the build scripts are made for '
                         f'Unity {UNITY_VERSION} (game {tested}). Use game {tested}; see '
                         '"Get the Game Files" in the README.')
    if info['version'] != tested:
        print(f'  Warning: this build was tested with game {tested}, not {info["version"]}. '
              'The build stops if the game changed in a way the scripts do not handle.')
        if not prompt.confirm('Continue anyway?', default=False):
            raise ValueError(f'Stopped: use game {tested}')
    return app, info


def game_copy_path(app, info, root, profile=SILKSONG):
    folder = f'{profile.folder_prefix}game-{info["version"]}'
    return root / folder / app.name if '/steamapps/' in str(app) else app


def game_copy(app, info, root, profile=SILKSONG):
    """Copy a Steam install so a Steam update cannot change files during a build."""
    target = game_copy_path(app, info, root, profile)
    if target == app:
        return app
    if target.is_dir():
        if game_info(target, profile) != info:
            raise ValueError(f'{target.parent} holds different game files than Steam. '
                             'Move that folder away and run again.')
        print(f'Using the game copy in {target.parent}')
        return target
    print(f'Copying the game to {target.parent} (about {profile.copy_gb} GB) so Steam updates cannot affect '
          'the build...', flush=True)
    partial = target.with_name(target.name + '.partial')
    if partial.exists():
        remove_tree(partial, target.parent)
    partial.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ditto', str(app), str(partial)], check=True)
    partial.rename(target)
    return target


# --- Tools --------------------------------------------------------------------

def unity_contents(path):
    if (path / 'Unity.app').is_dir():
        path = path / 'Unity.app'
    app = enclosing_app(path)
    if app.name != 'Unity.app':
        raise ValueError(f'Not Unity.app: {app}')
    return app / 'Contents'


def unity_version(contents):
    plist = contents / 'Info.plist'
    return plistlib.loads(plist.read_bytes()).get('CFBundleVersion') if plist.is_file() else None


def check_unity(text):
    contents = unity_contents(dropped_path(text))
    version = unity_version(contents)
    if version != UNITY_VERSION:
        raise ValueError(f'That is Unity {version}; Unity {UNITY_VERSION} is needed')
    return contents


def find_unity(config):
    places = [Path(config['unity'])] if config.get('unity') else []
    places.append(UNITY_EDITORS / UNITY_VERSION / 'Unity.app/Contents')
    secondary = Path.home() / 'Library/Application Support/UnityHub/secondaryInstallPath.json'
    try:
        places.append(Path(read_json(secondary)) / UNITY_VERSION / 'Unity.app/Contents')
    except (OSError, ValueError, TypeError):
        pass
    return next((p for p in places if unity_version(p) == UNITY_VERSION), None)


def unity_cli():
    found = shutil.which('unity')
    return Path(found) if found else UNITY_CLI if os.access(UNITY_CLI, os.X_OK) else None


def run_unity_cli(cli, *arguments):
    """Run the Unity CLI in this terminal so it can ask about licenses itself; report failure."""
    try:
        subprocess.run([str(cli), *arguments], check=True)
    except (OSError, subprocess.CalledProcessError) as ex:
        print(f'  The Unity CLI could not finish: {ex}')
        return False
    return True


def missing_cli_note():
    print('  The Unity CLI is not installed, so this script cannot install Unity. Install it with:\n'
          f'    {UNITY_CLI_SETUP}\n'
          '  (see https://docs.unity3d.com/hub/unity-cli), then run this script again,\n'
          '  or install Unity through Unity Hub yourself.')


def choose_unity(prompt, config, info):
    from .prepare import ios_support
    machine = platform.machine()
    cli = unity_cli()
    contents = find_unity(config)
    if contents is None:
        print(f'Unity {UNITY_VERSION} is not installed in {UNITY_EDITORS}.')
        if cli is None:
            missing_cli_note()
        elif prompt.confirm(f'Install Unity {UNITY_VERSION} ({machine}) with iOS Build Support through the '
                            'Unity CLI now? It needs about 10 GB'):
            if run_unity_cli(cli, 'install', UNITY_VERSION, '--changeset', info['changeset'],
                             '--module', 'ios', '--architecture', machine, '--yes'):
                contents = find_unity(config)
        if contents is None:
            contents = prompt.text(f'Drag Unity.app for Unity {UNITY_VERSION} into this window', check=check_unity)
    archs = macho_archs(contents / 'MacOS/Unity')
    if machine not in archs:
        raise ValueError(f'This Unity Editor is for {", ".join(sorted(archs)) or "another CPU"}, but this Mac '
                         f'is {machine}. Install the {machine} version of Unity {UNITY_VERSION}.')
    try:
        ios_support(contents)
    except ValueError:
        if cli is None:
            missing_cli_note()
            raise
        if not prompt.confirm('iOS Build Support is missing. Install it through the Unity CLI now?'):
            raise
        if not run_unity_cli(cli, 'install-modules', '--editor-version', UNITY_VERSION, '--module', 'ios',
                             '--architecture', machine, '--yes'):
            raise ValueError('Installing iOS Build Support failed. Add it in Unity Hub, then run again.')
        ios_support(contents)
    print(f'Unity: {contents.parent}')
    return contents


def check_xcode():
    try:
        result = subprocess.run(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], capture_output=True)
    except FileNotFoundError:
        result = None
    if result is None or result.returncode:
        raise ValueError('Xcode with the iOS SDK is needed. Install Xcode, open it once to finish installing '
                         'its components, then run: sudo xcode-select -s /Applications/Xcode.app')


def input_system(root):
    folder = root / f'input-system-{INPUT_SYSTEM}'
    package = folder / 'package'
    if (package / 'package.json').is_file():
        return package
    archive = root / f'input-system-{INPUT_SYSTEM}.tgz'
    if not archive.is_file() or sha256(archive) != INPUT_SYSTEM_SHA256:
        print(f'Downloading the official Unity Input System {INPUT_SYSTEM} package...', flush=True)
        partial = archive.with_name(archive.name + '.partial')
        subprocess.run(['curl', '-fL', '--retry', '3', '-o', str(partial), INPUT_SYSTEM_URL], check=True)
        if sha256(partial) != INPUT_SYSTEM_SHA256:
            partial.unlink()
            raise ValueError('The downloaded Input System package has an unexpected checksum')
        partial.replace(archive)
    staging = folder.with_name(folder.name + '.partial')
    for stale in (staging, folder):
        if stale.exists():
            remove_tree(stale, root)
    staging.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(staging, filter='data')
    staging.rename(folder)
    return package


# --- Build folder -------------------------------------------------------------

def remove_tree(path, parent):
    """Delete a generated folder, but only a direct child of the expected parent."""
    if path.is_symlink() or path.resolve().parent != parent.resolve():
        raise ValueError(f'Refusing to delete {path}')
    shutil.rmtree(path)


def source_digest(repo=REPO):
    """Every repository file that prepare or native reads, committed or not."""
    files = [repo / 'build.py'] + [p for folder in ('scripts', 'src') for p in (repo / folder).rglob('*')]
    digest = hashlib.sha256()
    for path in sorted((p for p in files if p.is_file()), key=lambda p: p.relative_to(repo).as_posix()):
        relative = path.relative_to(repo).as_posix()
        # The wizard only decides what to run; it does not shape the generated project.
        if '__pycache__' in path.parts or path.name == '.DS_Store' or relative == 'scripts/wizard.py':
            continue
        digest.update(relative.encode() + b'\0' + path.read_bytes() + b'\0')
    return digest.hexdigest()


def native_plan(native, fingerprint):
    """reuse: same inputs; keep: a finished project to set aside; discard: unfinished; new: nothing there."""
    if not native.exists():
        return 'new'
    stored = native / FINGERPRINT
    if stored.is_file():
        return 'reuse' if read_json(stored) == fingerprint else 'keep'
    manifest = native / 'build.json'
    return 'keep' if manifest.is_file() and read_json(manifest).get('prepared') else 'discard'


def bundle_id_default(config, root, profile=SILKSONG):
    settings = game_settings(config, profile)
    if settings.get('bundle_id'):
        return settings['bundle_id']
    manifests = root.glob(f'{profile.folder_prefix}native-*/build.json')
    for manifest in sorted(manifests, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            build = read_json(manifest)
            if by_key(build.get('game')) is profile:
                return build['bundle_id']
        except (OSError, ValueError, KeyError):
            continue
    return None


def check_bundle_id(profile=SILKSONG):
    def check(text):
        if not BUNDLE_ID.fullmatch(text):
            raise ValueError('Use letters, digits and hyphens separated by dots, '
                             f'for example {profile.bundle_example}')
        return text
    return check


def check_jobs(limit):
    def check(text):
        if not text.isdigit() or not 1 <= int(text) <= limit:
            raise ValueError(f'Enter a number from 1 to {limit}')
        return int(text)
    return check


def check_root(text):
    path = Path(dropped_path(text) if Path(text).expanduser().exists() else Path(text).expanduser()).resolve()
    repo = REPO.resolve()
    if path.is_relative_to(repo) and path != BUILD_FOLDER.resolve():
        raise ValueError(f'Inside the repository, only {BUILD_FOLDER} can be used')
    return path


# --- Steps --------------------------------------------------------------------

def pack_complete(resources, game_data):
    pack = resources / PACK_FOLDER / 'pack.json'
    marker = resources / '.resource-work.json'
    if not pack.is_file() or not marker.is_file():
        return False
    current = f'{UNITY_VERSION}:ios-r{RESOURCE_REVISION}:'
    return (read_json(marker).get('source') == str(game_data.resolve())
            and read_json(pack).get('compatibility', '').startswith(current))


def textures_complete(resources, game_data):
    """Hollow Knight: converted textures that match these game files."""
    from .resources import TEXTURE_INDEX, check_texture_index
    marker = resources / '.resource-work.json'
    if not (resources / TEXTURE_INDEX).is_file() or not marker.is_file():
        return False
    if read_json(marker).get('source') != str(game_data.resolve()):
        return False
    try:
        check_texture_index(game_data, resources)
    except (OSError, ValueError):
        return False
    return True


def build_all(args):
    from .native import build_native
    from .prepare import prepare
    from .resources import TEXTURE_INDEX, prepare_resources, zip_resources

    profile = by_key(getattr(args, 'game', None))
    prompt = Prompt(args.yes)
    config = read_json(CONFIG) if CONFIG.is_file() else {}
    settings = game_settings(config, profile)
    app_name = profile.app_names['en']
    prefix = profile.folder_prefix
    print(f'Building {app_name} for iOS')

    heading('Build folder')
    if 'build_root' not in config:
        config['build_root'] = str(prompt.text('Where should the build files go (about 25 GB)?',
                                               default=str(BUILD_FOLDER), check=check_root))
    root = Path(config['build_root'])
    root.mkdir(parents=True, exist_ok=True)
    (root / '.metadata_never_index').touch()
    print(f'Build folder: {root}  (change it in {CONFIG})')

    heading('Game')
    app, info = choose_game(prompt, config, profile)
    settings['game_app'] = str(app)

    heading('Tools')
    unity = choose_unity(prompt, config, info)
    config['unity'] = str(unity)
    check_xcode()
    print('Xcode: iOS SDK found')

    heading('Settings')
    print('Keep the bundle ID of your installed app so an update keeps its saves'
          + (' and resources.' if profile.addressables else '.'))
    settings['bundle_id'] = prompt.text('Bundle ID', default=bundle_id_default(config, root, profile),
                                        check=check_bundle_id(profile))
    cpus = min(32, os.cpu_count() or 6)
    config['native_jobs'] = prompt.text('Parallel jobs for the native compile', default=str(config.get('native_jobs', cpus)),
                                        check=check_jobs(32))
    resources = root / f'{prefix}resources-{info["version"]}'
    target = game_copy_path(app, info, root, profile)
    copy_needed = target != app and not target.is_dir()
    complete = pack_complete if profile.addressables else textures_complete
    convert = not complete(resources, target / 'Contents/Resources/Data')
    if convert:
        config['resource_jobs'] = prompt.text('Parallel jobs for resource conversion (each uses a lot of memory)',
                                              default=str(config.get('resource_jobs', 2)), check=check_jobs(8))
    write_json(CONFIG, config)

    free = shutil.disk_usage(root).free / 1e9
    if free < FREE_SPACE_GB + (profile.copy_gb if copy_needed else 0):
        print(f'  Warning: only {free:.0f} GB free in {root}.')
        if not prompt.confirm('Continue anyway?', default=False):
            raise ValueError('Stopped: not enough free disk space')

    heading('Game files')
    game_data = game_copy(app, info, root, profile) / 'Contents/Resources/Data'
    package = input_system(root)

    heading('Resources')
    if convert:
        marker = resources / '.resource-work.json'
        if marker.is_file() and read_json(marker).get('source') != str(game_data.resolve()):
            raise ValueError(f'{resources} was converted from other game files. Move it away and run again.')
        print(('Converting resources' if profile.addressables else 'Converting textures to ASTC')
              + '. The first conversion can take a long time; if interrupted, run the script again to resume.',
              flush=True)
        prepare_resources(SimpleNamespace(game_data=game_data, output=resources,
                                          jobs=config['resource_jobs'], refresh=False))
    else:
        print(f'Already converted: {resources}')
    # What the app was built against: Silksong's pack, or Hollow Knight's texture index.
    pack_info = read_json(resources / PACK_FOLDER / 'pack.json' if profile.addressables
                          else resources / TEXTURE_INDEX)

    heading('iOS project')
    fingerprint = dict(schema=1, sources=source_digest(), game=str(game_data),
                       game_info=info, unity=str(unity), input_system=str(package), pack=pack_info,
                       bundle_id=settings['bundle_id'], app_name=app_name, version=APP_VERSION,
                       build=BUILD_NUMBER, diagnostics=False, metal_hud=False)
    native = root / f'{prefix}native-{info["version"]}'
    previous = native.with_name(native.name + '.previous')
    plan = native_plan(native, fingerprint)
    if plan == 'reuse':
        print('Nothing changed since the last prepare; reusing the project and its compile cache.')
    elif plan == 'keep':
        if previous.exists():
            remove_tree(previous, root)
        native.rename(previous)
        print(f'Sources or settings changed; the last build is kept as {previous.name}.')
    elif plan == 'discard':
        print(f'{native.name} is an unfinished project; replacing it.')
        remove_tree(native, root)
    if plan != 'reuse':
        prepare(SimpleNamespace(game_data=game_data, unity_data=unity, input_system=package,
                                resources=resources, output=native, bundle_id=settings['bundle_id'],
                                app_name=app_name, version=APP_VERSION, build_number=BUILD_NUMBER,
                                diagnostics=False, metal_hud=False))
        write_json(native / FINGERPRINT, fingerprint)

    heading('Native build')
    built = native / 'output' / f'{profile.product}-{APP_VERSION}-unsigned.ipa'
    if read_json(native / 'build.json').get('native_built') and built.is_file():
        print('Already built from these inputs.')
    else:
        build_native(SimpleNamespace(work=native, jobs=config['native_jobs']))
    output = root / 'output'
    output.mkdir(exist_ok=True)
    ipa = output / f'{profile.product}-{APP_VERSION}-game{info["version"]}-unsigned.ipa'
    if ipa.exists():
        ipa.unlink()
    try:
        os.link(built, ipa)
    except OSError:
        shutil.copyfile(built, ipa)

    if not profile.addressables:
        heading('Done')
        print(f'IPA: {ipa}')
        print('Install the IPA. Everything the game needs is inside it; there is no resource pack to import.')
        settings['last_textures'] = pack_info
        write_json(CONFIG, config)
        return

    heading('Resource ZIP')
    archive = output / f'{PACK_FOLDER}-game{info["version"]}.zip'
    record = archive.with_suffix('.json')
    if archive.is_file() and record.is_file() and read_json(record) == pack_info:
        print(f'Up to date: {archive}')
    elif prompt.confirm('Create the resource ZIP for importing on the iPad (about 2.5 GB)?'):
        for stale in (archive, archive.with_name(archive.name + '.partial'), record):
            if stale.exists():
                stale.unlink()
        zip_resources(SimpleNamespace(resources=resources, output=archive))
        write_json(record, pack_info)

    heading('Done')
    print(f'IPA: {ipa}')
    if archive.is_file():
        print(f'Resource ZIP: {archive}')
    print(f'Resource folder: {resources / PACK_FOLDER}')
    last = config.get('last_pack')
    if last == pack_info:
        print('The resource pack is the same as in your last build: installing the IPA is enough.')
    elif last is None:
        print('Import the resource pack on the iPad after installing the IPA (see "Import Resources" in the README).')
    else:
        print('The resource pack changed: on the iPad, move the old SilksongResources-v1 out of the app folder, '
              'then import the new one.')
    config['last_pack'] = pack_info
    write_json(CONFIG, config)

