"""Game detection, the Hollow Knight scene header patch and its IPA checks."""
from pathlib import Path
import json
import plistlib
import struct
import tempfile
import unittest
import zipfile

from scripts.common import UNITY_VERSION
from scripts.games import HOLLOW_KNIGHT, SILKSONG, by_key, detect
from scripts.launch import switch_keys
from scripts.native import inspect_ipa
from scripts.prepare import SCENE_FILE, runtime_sources, set_target_platform
from scripts.resources import TEXTURE_FILE, TEXTURE_INDEX, check_texture_index, texture_policy
from scripts.texture_conversion import stream_layout


def serialized_header(platform, version=22, unity=UNITY_VERSION):
    # Big-endian header of format 22, then little-endian metadata.
    header = struct.pack('>IIII', 0, 0, version, 0) + bytes([0, 0, 0, 0])
    header += struct.pack('>IqqQ', 100, 1000, 4096, 0)
    return header + unity.encode() + b'\0' + struct.pack('<i', platform) + b'\1' * 32


class Games(unittest.TestCase):
    def test_detects_both_games_from_app_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for title, game in (('Hollow Knight', HOLLOW_KNIGHT), ('Hollow Knight Silksong', SILKSONG)):
                (data / 'app.info').write_text(f'Team Cherry\n{title}', encoding='utf-8')
                self.assertIs(detect(data), game)
            (data / 'app.info').write_text('Team Cherry\nOther', encoding='utf-8')
            with self.assertRaises(ValueError):
                detect(data)
        self.assertIs(by_key(None), SILKSONG)
        with self.assertRaises(ValueError):
            by_key('other')

    def test_platform_patch_changes_only_the_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'level1'
            original = serialized_header(2)
            path.write_bytes(original)
            set_target_platform(path, 9)
            patched = path.read_bytes()
            offset = 48 + len(UNITY_VERSION) + 1
            self.assertEqual(struct.unpack('<i', patched[offset:offset + 4])[0], 9)
            self.assertEqual(patched[:offset] + patched[offset + 4:], original[:offset] + original[offset + 4:])
            for bad in (serialized_header(2, version=21), serialized_header(2, unity='2020.3.1f1'),
                        serialized_header(19)):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    set_target_platform(path, 9)

    def test_texture_streams_must_cover_the_whole_resource(self):
        raw = b'A' * 100 + b'\0' * 12 + b'B' * 50 + b'\0' * 14
        self.assertTrue(stream_layout(raw, [(112, 50), (0, 100)]))
        self.assertFalse(stream_layout(raw, [(0, 100)]))            # B is not a texture
        self.assertFalse(stream_layout(raw, [(0, 100), (112, 80)]))  # runs past the end
        self.assertFalse(stream_layout(raw, [(0, 60), (50, 50)]))    # overlapping streams
        self.assertFalse(stream_layout(raw + b'C', [(0, 100), (112, 50)]))
        self.assertTrue(stream_layout(b'', []))

    def test_texture_files_and_index_match_the_game(self):
        for name in ('sharedassets12.assets', 'resources.assets', 'globalgamemanagers.assets'):
            self.assertTrue(TEXTURE_FILE.fullmatch(name), name)
        for name in ('level3', 'sharedassets1.assets.resS', 'globalgamemanagers', 'resources.resource'):
            self.assertFalse(TEXTURE_FILE.fullmatch(name), name)
        with tempfile.TemporaryDirectory() as tmp:
            game, textures = Path(tmp) / 'game', Path(tmp) / 'textures'
            (textures / 'Data').mkdir(parents=True)
            game.mkdir()
            (game / 'sharedassets1.assets').write_bytes(b'x' * 10)
            (game / 'resources.assets').write_bytes(b'y' * 20)
            (game / 'level1').write_bytes(b'z')
            files = {'sharedassets1.assets': dict(source_bytes=10, changed=True),
                     'resources.assets': dict(source_bytes=20, changed=False)}
            index = dict(schema=1, game='hollow-knight', policy=texture_policy(), files=files)
            (textures / TEXTURE_INDEX).write_text(json.dumps(index), encoding='utf-8')
            with self.assertRaises(ValueError):  # the converted file is missing
                check_texture_index(game, textures)
            (textures / 'Data/sharedassets1.assets').write_bytes(b'converted')
            self.assertEqual(check_texture_index(game, textures), ['sharedassets1.assets'])
            (game / 'sharedassets2.assets').write_bytes(b'new')  # a game update
            with self.assertRaises(ValueError):
                check_texture_index(game, textures)
            (game / 'sharedassets2.assets').unlink()
            index['policy'] = dict(index['policy'], revision=-1)
            (textures / TEXTURE_INDEX).write_text(json.dumps(index), encoding='utf-8')
            with self.assertRaises(ValueError):
                check_texture_index(game, textures)

    def test_scene_files_and_runtime_sources(self):
        for name in ('level0', 'level500', 'sharedassets1106.assets'):
            self.assertTrue(SCENE_FILE.fullmatch(name), name)
        for name in ('level1.resS', 'sharedassets1.assets.resS', 'resources.assets', 'globalgamemanagers'):
            self.assertFalse(SCENE_FILE.fullmatch(name), name)
        names = [p.name for p in runtime_sources(HOLLOW_KNIGHT)]
        self.assertEqual(names.count('NativeBootstrap.cs'), 1)
        self.assertNotIn('NativeResourceStore.cs', names)
        self.assertIn('hollow-knight', str(runtime_sources(HOLLOW_KNIGHT)[-1]))
        self.assertIn('NativeResourceStore.cs', [p.name for p in runtime_sources(SILKSONG)])

    def test_hollow_knight_ipa_has_every_scene_and_no_pack_settings(self):
        manifest = dict(game='hollow-knight', bundle_id='org.example.hk', version='1.0.0', build='1',
                        resource_contract=None, scenes=2, launch_ui=True)
        with tempfile.TemporaryDirectory() as tmp:
            ipa = Path(tmp) / 'synthetic.zip'
            for missing_scene, keys in ((False, switch_keys(HOLLOW_KNIGHT)), (True, switch_keys(HOLLOW_KNIGHT)),
                                        (False, switch_keys(SILKSONG))):
                with zipfile.ZipFile(ipa, 'w') as z:
                    prefix = 'Payload/HollowKnightNative.app/'
                    z.writestr(prefix + 'Info.plist', plistlib.dumps(dict(
                        CFBundleIdentifier='org.example.hk', CFBundleShortVersionString='1.0.0', CFBundleVersion='1')))
                    files = ['Unity-iPhone', 'Frameworks/UnityFramework.framework/UnityFramework',
                             'Data/Managed/Metadata/global-metadata.dat', 'Assets.car',
                             'Data/Raw/native-launch/strings.json', 'Data/level0', 'Data/sharedassets0.assets',
                             'Data/level1', 'Data/level1.resS']
                    if not missing_scene:
                        files.append('Data/sharedassets1.assets')
                    for language in ('en', 'zh-Hans', 'zh-Hant'):
                        files += [f'{language}.lproj/InfoPlist.strings', f'Settings.bundle/{language}.lproj/Root.strings']
                    for name in files:
                        z.writestr(prefix + name, b'synthetic')
                    z.writestr(prefix + 'Settings.bundle/Root.plist', plistlib.dumps(dict(
                        PreferenceSpecifiers=[dict(Key=key) for key in sorted(keys)])))
                if missing_scene or keys != switch_keys(HOLLOW_KNIGHT):
                    with self.assertRaises(ValueError):
                        inspect_ipa(ipa, manifest)
                else:
                    self.assertEqual(inspect_ipa(ipa, manifest)['resource_storage'], 'app')


if __name__ == '__main__':
    unittest.main()
