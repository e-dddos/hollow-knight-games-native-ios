from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts.common import BUILD_FOLDER, REPO, UNITY_VERSION, output_directory, write_json
from scripts import wizard
from scripts.wizard import (FINGERPRINT, check_bundle_id, dropped_path, macho_archs, native_plan,
                            remove_tree, source_digest)


class WizardTests(unittest.TestCase):
    def test_dragged_paths_are_unescaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'Hollow Knight Silksong.app'
            app.mkdir()
            escaped = str(app).replace(' ', '\\ ') + ' '
            for text in (escaped, f"'{app}'", f'"{app}" ', str(app)):
                self.assertEqual(dropped_path(text), app.resolve())
            with self.assertRaises(ValueError):
                dropped_path(str(app) + '-missing')

    def test_build_folder_is_the_only_output_inside_the_repository(self):
        self.assertEqual(output_directory(BUILD_FOLDER / 'native-x'), (BUILD_FOLDER / 'native-x').resolve())
        for path in (BUILD_FOLDER, REPO / 'scripts/out', REPO / 'output'):
            with self.assertRaises(ValueError):
                output_directory(path)
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / 'game'
            with self.assertRaises(ValueError):
                output_directory(game / 'out', game)

    def test_native_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / 'native-1'
            self.assertEqual(native_plan(native, {'a': 1}), 'new')
            native.mkdir()
            self.assertEqual(native_plan(native, {'a': 1}), 'discard')
            write_json(native / 'build.json', dict(prepared=True))
            self.assertEqual(native_plan(native, {'a': 1}), 'keep')
            write_json(native / FINGERPRINT, {'a': 1})
            self.assertEqual(native_plan(native, {'a': 1}), 'reuse')
            self.assertEqual(native_plan(native, {'a': 2}), 'keep')

    def test_source_digest_sees_uncommitted_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'scripts').mkdir()
            (repo / 'src/runtime').mkdir(parents=True)
            (repo / 'build.py').write_text('x')
            (repo / 'src/runtime/A.cs').write_text('one')
            (repo / 'scripts/wizard.py').write_text('w1')
            first = source_digest(repo)
            (repo / 'scripts/wizard.py').write_text('w2')
            self.assertEqual(source_digest(repo), first)
            (repo / 'src/runtime/A.cs').write_text('two')
            self.assertNotEqual(source_digest(repo), first)

    def test_remove_tree_only_deletes_direct_children(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'root'
            (root / 'a/b').mkdir(parents=True)
            with self.assertRaises(ValueError):
                remove_tree(root / 'a/b', root)
            remove_tree(root / 'a', root)
            self.assertFalse((root / 'a').exists())

    def test_macho_archs(self):
        with tempfile.TemporaryDirectory() as tmp:
            thin, fat = Path(tmp) / 'thin', Path(tmp) / 'fat'
            thin.write_bytes(bytes.fromhex('cffaedfe07000001') + bytes(24))
            fat.write_bytes(struct.pack('>II', 0xCAFEBABE, 2) + struct.pack('>5I', 0x01000007, 3, 0, 0, 0)
                            + struct.pack('>5I', 0x0100000C, 0, 0, 0, 0))
            self.assertEqual(macho_archs(thin), {'x86_64'})
            self.assertEqual(macho_archs(fat), {'x86_64', 'arm64'})

    def test_bundle_id(self):
        self.assertEqual(check_bundle_id('com.example.silksong'), 'com.example.silksong')
        for bad in ('silksong', 'com..x', 'com.ex ample'):
            with self.assertRaises(ValueError):
                check_bundle_id(bad)


    def test_unity_install_goes_through_the_cli_and_falls_back_to_dragging(self):
        prompt = mock.Mock()
        prompt.confirm.return_value = True
        prompt.text.side_effect = RuntimeError('asked to drag Unity.app')
        info = dict(changeset='abc123')
        cli = Path('/opt/unity')
        failed = subprocess.CalledProcessError(1, 'unity')
        with mock.patch.object(wizard, 'find_unity', return_value=None), \
                mock.patch.object(wizard, 'unity_cli', return_value=cli), \
                mock.patch.object(wizard.subprocess, 'run', side_effect=failed) as run, \
                mock.patch('builtins.print'):
            with self.assertRaisesRegex(RuntimeError, 'drag'):
                wizard.choose_unity(prompt, {}, info)
        command = run.call_args.args[0]
        self.assertEqual(command[:3], [str(cli), 'install', UNITY_VERSION])
        self.assertIn('--changeset', command)
        self.assertIn('abc123', command)
        self.assertNotIn('--headless', command)
        prompt.confirm.reset_mock()
        with mock.patch.object(wizard, 'find_unity', return_value=None), \
                mock.patch.object(wizard, 'unity_cli', return_value=None), \
                mock.patch('builtins.print'):
            with self.assertRaisesRegex(RuntimeError, 'drag'):
                wizard.choose_unity(prompt, {}, info)
        prompt.confirm.assert_not_called()

if __name__ == '__main__':
    unittest.main()
