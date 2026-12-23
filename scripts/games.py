"""The games this pipeline builds, and what differs between them."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Game:
    key: str
    # The product name on the second line of the game's Data/app.info.
    title: str
    # The .app folder inside the IPA, and the start of the IPA's file name.
    product: str
    # Home screen names by launch UI language.
    app_names: dict = field(default_factory=dict)
    # Silksong loads its scenes from Addressables bundles in a Documents pack;
    # Hollow Knight keeps every scene in the app's own Data folder.
    addressables: bool = True
    # src/runtime files left out of NativeCompatibility.dll, and the folder
    # (under src/) whose .cs files are added to it instead.
    runtime_skip: tuple = ()
    runtime_extra: str = ''
    defines: tuple = ()
    # Compatibility patches of the generated C++ that must be found.
    required_patches: bool = True


SILKSONG = Game(
    key='silksong', title='Hollow Knight Silksong', product='SilksongNative',
    app_names={'en': 'Hollow Knight: Silksong', 'zh-Hans': '空洞骑士：丝之歌', 'zh-Hant': '空洞騎士：絲之歌'})

HOLLOW_KNIGHT = Game(
    key='hollow-knight', title='Hollow Knight', product='HollowKnightNative',
    app_names={'en': 'Hollow Knight', 'zh-Hans': '空洞骑士', 'zh-Hant': '空洞騎士'},
    addressables=False,
    runtime_skip=('NativeBootstrap.cs', 'NativeResourceStore.cs'),
    runtime_extra='hollow-knight', defines=('HOLLOW_KNIGHT',),
    # The Silksong display, mouse UI and controller identity patches match
    # Silksong methods; Hollow Knight equivalents are not written yet.
    required_patches=False)

GAMES = {game.key: game for game in (SILKSONG, HOLLOW_KNIGHT)}


def detect(game_data):
    """Find the game from Data/app.info: company on line 1, product on line 2."""
    lines = (game_data / 'app.info').read_text(encoding='utf-8', errors='replace').splitlines()
    title = lines[1].strip() if len(lines) > 1 else ''
    for game in GAMES.values():
        if game.title == title:
            return game
    raise ValueError(f'Unsupported game: {title or "unknown"} (app.info)')


def by_key(key):
    """A prepared build's game; builds from before profiles existed are Silksong."""
    try:
        return GAMES[key or SILKSONG.key]
    except KeyError:
        raise ValueError(f'Unknown game in build manifest: {key}') from None
