"""Create the entire native project from the user's game and official tools."""
from pathlib import Path
import json
import os
import platform
import plistlib
import re
import shutil
import struct
import sys

from .common import (PACK_FOLDER, REPO, UNITY_VERSION, output_directory,
                     read_json, require_files, run, write_json)
from .games import SILKSONG, detect
from .resources import (Catalog, catalog_bundles, check_texture_index, compatibility_id,
                        resource_contract, validate_index)

STARTUP_FILES = ['globalgamemanagers', 'globalgamemanagers.assets', 'resources.assets',
                 'level0', 'sharedassets0.assets', 'Resources/unity_builtin_extra']
# Built-in scenes and their shared assets, beside STARTUP_FILES in the game's Data folder.
SCENE_FILE = re.compile(r'level\d+|sharedassets\d+\.assets')
IOS_PLATFORM = 9


def set_target_platform(path, platform):
    """Change only the build target in a serialized file's header (format 22)."""
    with open(path, 'r+b') as stream:
        header = stream.read(256)
        if len(header) < 48 or struct.unpack('>I', header[8:12])[0] != 22:
            raise ValueError(f'Unsupported serialized file format: {path.name}')
        end = header.index(b'\0', 48)
        if header[48:end].decode('ascii', 'replace') != UNITY_VERSION:
            raise ValueError(f'{path.name} was not made with Unity {UNITY_VERSION}')
        order = '<i' if header[16] == 0 else '>i'
        if struct.unpack(order, header[end + 1:end + 5])[0] not in (2, platform):
            raise ValueError(f'{path.name} is not a macOS build file')
        stream.seek(end + 1)
        stream.write(struct.pack(order, platform))


def ios_support(unity):
    roots = [unity]
    if unity.name == 'Contents' and unity.parent.suffix == '.app':
        # macOS installs optional modules beside Unity.app, outside its signature.
        roots.insert(0, unity.parent.parent)
    for root in roots:
        candidate = root / 'PlaybackEngines/iOSSupport'
        if candidate.is_dir():
            return candidate
    raise ValueError(f'iOS Build Support is not installed for this Unity Editor: {unity}')


def stage_managed(game, unity, destination, profile=SILKSONG):
    bcl = unity / 'MonoBleedingEdge/lib/mono/unityaot-macos'
    engine = ios_support(unity) / 'Variations/il2cpp/Releasearm64_managed'
    destination.mkdir(parents=True)
    for folder in (game / 'Managed', bcl, bcl / 'Facades', engine):
        files = sorted(folder.glob('*.dll'))
        if not files:
            raise ValueError(f'No assemblies in {folder}')
        for source in files:
            shutil.copyfile(source, destination / source.name)
    require_files(destination, ['Assembly-CSharp.dll', 'UnityEngine.CoreModule.dll', 'Unity.InputSystem.dll']
                  + (['Unity.ResourceManager.dll'] if profile.addressables else []))


def tool(unity, relative):
    candidate = unity / relative
    if os.name == 'nt':
        candidate = candidate.with_suffix('.exe')
    if not candidate.is_file():
        raise ValueError(f'Tool not installed: {candidate}')
    return candidate


def runtime_sources(profile):
    sources = [p for p in sorted((REPO / 'src/runtime').glob('*.cs')) if p.name not in profile.runtime_skip]
    if profile.runtime_extra:
        sources += sorted((REPO / 'src' / profile.runtime_extra).glob('*.cs'))
    return sources


def compile_helper(unity, package, managed, work, diagnostics, profile=SILKSONG):
    package_info = read_json(package / 'package.json')
    if package_info.get('name') != 'com.unity.inputsystem' or package_info.get('version') != '1.14.2':
        raise ValueError('Input System package must be the official 1.14.2 package')
    source = package / 'InputSystem/Plugins/iOS/IOSGameController.cs'
    require_files(package, [source.relative_to(package).as_posix(), 'LICENSE.md'])
    args = ['-nologo', '-target:library', '-nostdlib+', '-optimize+', '-unsafe+',
            '-define:' + ';'.join(('UNITY_IOS',) + profile.defines),
            f'-out:"{managed / "NativeCompatibility.dll"}"']
    args += [f'-r:"{p}"' for p in sorted(managed.glob('*.dll'))]
    args += [f'"{p}"' for p in runtime_sources(profile)]
    args.append(f'"{source}"')
    response = work / 'helper.rsp'
    response.write_text('\n'.join(args), encoding='utf-8')
    run([tool(unity, 'NetCoreRuntime/dotnet'), unity / 'DotNetSdkRoslyn/csc.dll', '@' + str(response)],
        work / 'logs/helper.log')


def startup_assets(game, ios, data, profile=SILKSONG, textures=None, converted=()):
    """Write the Data folder's asset files. Files named in converted are
    taken, with their .resS, from the textures folder instead of the game."""
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = UNITY_VERSION
    def source(name):
        return textures / name if name in converted else game / name
    data.mkdir(parents=True)
    for name in STARTUP_FILES:
        env = UnityPy.load(str(source(name)))
        af, = env.files.values()
        if name == 'level0' and profile.addressables:
            # Silksong's Loader starts Addressables; NativeBootstrap starts it
            # once the Documents resource pack has been checked.
            loaders = 0
            for obj in af.objects.values():
                if obj.type.name == 'GameObject':
                    tree = obj.read_typetree()
                    if tree['m_Name'] == 'Loader':
                        tree['m_IsActive'] = False
                        obj.save_typetree(tree)
                        loaders += 1
            if loaders != 1:
                raise ValueError('Unsupported bootstrap scene: expected one Loader')
        if name == 'globalgamemanagers':
            count = 0
            for obj in af.objects.values():
                if obj.type.name == 'BuildSettings':
                    tree = obj.read_typetree()
                    tree['m_Version'] = UNITY_VERSION
                    tree['m_GraphicsAPIs'] = [16]
                    obj.save_typetree(tree)
                    count += 1
            if count != 1:
                raise ValueError('Unsupported game BuildSettings')
        af.unity_version = UNITY_VERSION
        af._m_target_platform = 9
        af.mark_changed()
        target = data / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(af.save())
    scenes = 0
    if not profile.addressables:
        # Every other scene file goes into the app unchanged except for its
        # build target. Their streamed textures (.resS) and audio (.resource)
        # are plain data, copied below.
        for path in sorted(game.iterdir()):
            if path.is_file() and SCENE_FILE.fullmatch(path.name) and path.name not in STARTUP_FILES:
                shutil.copyfile(source(path.name), data / path.name)
                set_target_platform(data / path.name, IOS_PLATFORM)
                scenes += 1
        for path in game.glob('*.resource'):
            shutil.copyfile(path, data / path.name)
    for path in game.glob('*.resS'):
        shutil.copyfile(source(path.name.removesuffix('.resS')).with_name(path.name), data / path.name)
    shutil.copyfile(ios / 'Data/Resources/unity default resources', data / 'Resources/unity default resources')
    shutil.copyfile(game / 'app.info', data / 'app.info')
    (data / 'boot.config').write_text(
        'gfx-threading-mode=4\nwait-for-native-debugger=0\nhdr-display-enabled=0\nscripting-runtime-version=latest\n',
        encoding='utf-8')
    assemblies = read_json(game / 'ScriptingAssemblies.json')
    if len(assemblies['names']) != len(assemblies['types']):
        raise ValueError('Invalid scripting assemblies list')
    assemblies['names'].append('NativeCompatibility.dll')
    assemblies['types'].append(assemblies['types'][assemblies['names'].index('Assembly-CSharp.dll')])
    write_json(data / 'ScriptingAssemblies.json', assemblies)
    callbacks = read_json(game / 'RuntimeInitializeOnLoads.json')
    callbacks['root'] += [dict(assemblyName='NativeCompatibility', nameSpace='',
                              className='NativeBootstrap', methodName=name,
                              loadTypes=kind, isUnityClass=False)
                          for name, kind in [('Install', 3), ('Boot', 0)]]
    write_json(data / 'RuntimeInitializeOnLoads.json', callbacks)
    return scenes


def prepare(args):
    game = args.game_data.expanduser().resolve()
    unity = args.unity_data.expanduser().resolve()
    package = args.input_system.expanduser().resolve()
    profile = detect(game)
    args.app_name = args.app_name or profile.app_names['en']
    if args.resources is None:
        raise ValueError(f'{profile.title} needs --resources, the folder made by build.py resources')
    resources = args.resources.expanduser().resolve()
    output = output_directory(args.output, game, unity, package, resources)
    if output.exists():
        raise ValueError('Use a fresh output directory; preparation never overwrites an existing build')
    if not re.fullmatch(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+', args.bundle_id):
        raise ValueError('Invalid application bundle identifier')
    if not re.fullmatch(r'\d+\.\d+\.\d+', args.version) or not args.build_number.isdigit():
        raise ValueError('Use a three-part numeric version and an integer build number')
    require_files(game, STARTUP_FILES + ['app.info', 'ScriptingAssemblies.json',
                         'RuntimeInitializeOnLoads.json', 'Managed/Assembly-CSharp.dll'])
    ios = ios_support(unity)
    require_files(ios, ['Trampoline/Unity-iPhone.xcodeproj/project.pbxproj',
                       'Trampoline/Libraries/libiPhone-lib.a', 'Data/Resources/unity default resources'])
    require_files(unity, ['DotNetSdkRoslyn/csc.dll'])
    require_files(package, ['package.json', 'LICENSE.md', 'InputSystem/Plugins/iOS/IOSGameController.cs'])
    import UnityPy
    env = UnityPy.load(str(game / 'globalgamemanagers'))
    af, = env.files.values()
    if af.unity_version not in (UNITY_VERSION, UNITY_VERSION + '-uum-100966-branch1'):
        raise ValueError(f'Unsupported game Unity version: {af.unity_version}; expected {UNITY_VERSION}')
    output.mkdir(parents=True)
    contract = check_resources(game, resources, output) if profile.addressables else None
    # Hollow Knight: asset files whose textures were converted to ASTC.
    converted = set() if profile.addressables else set(check_texture_index(game, resources))
    managed = output / 'managed'
    stage_managed(game, unity, managed, profile)
    compile_helper(unity, package, managed, output, args.diagnostics, profile)
    project = output / 'project'
    build_project(game, unity, ios, output, project, profile)
    data = project / 'Data'
    scenes = startup_assets(game, ios, data, profile, resources / 'Data' if converted else None, converted)
    shutil.copytree(output / 'metadata', data / 'Managed')
    if contract is None:
        (data / 'Raw').mkdir()
    else:
        shutil.copytree(resources / 'program/Raw', data / 'Raw')
        write_json(data / 'Raw/native-resource-index.json', contract)
    videos = finish_project(game, package, project, data, args, profile)
    manifest = dict(schema=1, game=profile.key, unity=UNITY_VERSION, bundle_id=args.bundle_id,
                    app_name=args.app_name, version=args.version, build=args.build_number,
                    diagnostics=args.diagnostics, metal_hud=args.metal_hud, resource_contract=contract,
                    launch_ui=True, videos=videos, scenes=scenes, prepared=True, native_built=False)
    write_json(output / 'build.json', manifest)
    print(f'Prepared complete native build: {output}\nNext, on macOS: python3 build.py native --work "{output}"')


def check_resources(game, resources, output):
    """Check Silksong's converted resource pack against this game; return its contract."""
    index = validate_index(read_json(resources / PACK_FOLDER / 'resource-index.json'),
                           resources / PACK_FOLDER / 'aa/StandaloneOSX')
    if read_json(resources / PACK_FOLDER / 'pack.json') != index['pack']:
        raise ValueError('Resources are incomplete')
    if set(catalog_bundles(Catalog(game / 'StreamingAssets/aa/catalog.bin'))) != {r['bundle'] for r in index['bundles']}:
        raise ValueError('Resource pack does not match this game catalog')
    # Small catalog comparison prevents accidental reuse across game updates.
    from .resources import adapt_catalog
    adapt_catalog(game / 'StreamingAssets/aa/catalog.bin', output / 'catalog-check')
    if (output / 'catalog-check/catalog.bin').read_bytes() != (resources / 'program/Raw/aa/catalog.bin').read_bytes():
        raise ValueError('Resource catalog was prepared from different game files')
    if index['pack']['compatibility'] != compatibility_id((output / 'catalog-check/catalog.hash').read_text().strip()):
        raise ValueError('Resource compatibility version does not match this game catalog')
    return resource_contract(index)


def build_project(game, unity, ios, output, project, profile):
    """Copy Unity's iOS project template and convert the game's code to C++ into it."""
    shutil.copytree(ios / 'Trampoline', project, ignore=shutil.ignore_patterns('*sim*', '*-dev.a'))
    # Keep only the IL2CPP host tool for this Mac's CPU.
    other_host = 'deploy_arm64' if platform.machine() == 'x86_64' else 'deploy_x86_64'
    shutil.copytree(ios / 'il2cpp', output / 'IL2CPP', ignore=shutil.ignore_patterns(other_host, '*.pdb'))
    cpp = project / 'Il2CppOutput'
    command = [tool(unity, 'il2cpp/build/deploy/il2cpp'), '--convert-to-cpp', '--platform=iOS',
               '--architecture=arm64', '--dotnetprofile=unityaot-macos', '--static-lib-il2-cpp',
               '--directory=' + str(output / 'managed'), '--generatedcppdir=' + str(cpp),
               '--data-folder=' + str(output / 'metadata'), '--emit-null-checks',
               '--enable-array-bounds-check', '--enable-stacktrace', '--jobs=4']
    run(command, output / 'logs/il2cpp-convert.log', cwd=output)
    run([sys.executable, REPO / 'scripts/patch_generated_compat.py', '--cpp', cpp, '--game', profile.key],
        output / 'logs/patches.log', cwd=output)
    preprocessor = project / 'Classes/Preprocessor.h'
    source = preprocessor.read_text(encoding='utf-8')
    if '#define PLATFORM_IOS    0' not in source:
        raise ValueError('Unexpected official iOS template version')
    preprocessor.write_text(source.replace('#define PLATFORM_IOS    0', '#define PLATFORM_IOS    1')
                           .replace('#define UNITY_USES_IAD 1', '#define UNITY_USES_IAD 0'), encoding='utf-8')


def finish_project(game, package, project, data, args, profile):
    """Add touch controls, cutscenes, native code, notices and app settings; return the video count."""
    shutil.copytree(REPO / 'src/touch', data / 'Raw/native-touch')
    # Since 1.1 cutscenes are H.264 files that the original player streams from
    # streamingAssetsPath (Data/Raw on iOS); earlier releases kept them in bundles.
    # Hollow Knight keeps its cutscenes there too.
    videos = sorted((game / 'StreamingAssets').glob('*.mp4'))
    for video in videos:
        shutil.copyfile(video, data / 'Raw' / video.name)
    for source in (REPO / 'src/runtime').iterdir():
        if source.suffix in ('.mm', '.h'):
            shutil.copyfile(source, project / 'Libraries' / source.name)
    notices = data / 'ThirdPartyNotices'
    notices.mkdir()
    shutil.copyfile(package / 'LICENSE.md', notices / 'Unity-InputSystem-LICENSE.md')
    for name in ('Third Party Notices.md', 'Third Party Notices.txt'):
        if (package / name).is_file():
            shutil.copyfile(package / name, notices / name)
    shutil.copyfile(REPO / 'LICENSE', notices / 'Builder-LICENSE.txt')
    info_path = project / 'Info.plist'
    info = plistlib.loads(info_path.read_bytes())
    info.update(CFBundleDisplayName=args.app_name, CFBundleShortVersionString=args.version,
                CFBundleVersion=args.build_number, UIFileSharingEnabled=True,
                LSSupportsOpeningDocumentsInPlace=True, UIRequiresFullScreen=True,
                UISupportedInterfaceOrientations=['UIInterfaceOrientationLandscapeLeft',
                                                  'UIInterfaceOrientationLandscapeRight'])
    info_path.write_bytes(plistlib.dumps(info))
    from .mouse import configure_mouse
    configure_mouse(project)
    from .launch import configure
    configure(project, game, args.diagnostics, args.metal_hud, profile)
    return len(videos)
