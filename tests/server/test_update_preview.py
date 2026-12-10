import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'server'))
import update_preview as preview


class UpdatePreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.input = self.home / 'input'
        self.src = self.input / 'lsb-source'
        self.state = self.home / 'state'
        self.state.mkdir()
        for name in ('src', 'sql', 'modules', 'settings'):
            (self.src / name).mkdir(parents=True)
        for name in ('CMakeLists.txt', 'modules/init.txt', 'modules/module_utils.lua'):
            (self.src / name).write_text('\n')
        (self.src / 'settings/login.lua').write_text("CLIENT_VER = '30260904_1',\n")
        self.identity = dict(repository='LandSandBoat/server', commit='8' * 40, snapshot_id='abc')
        self.write(self.input / 'source-identity.json', self.identity)
        self.build = dict(allocator='jemalloc', state='passed', build_id='test-1', selected_source=self.identity,
                          source=dict(expected_client='30260904_1'))
        self.active = 'a' * 36
        self.staged = 'b' * 36

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def show(self, solo=False):
        return preview.preview(self.input, self.state, solo)

    def test_build_stage_check_deploy_and_launcher_only(self):
        self.assertEqual(self.show()['next_step'], 2)
        self.write(self.state / 'source-build/server/android-build.json', self.build)
        self.assertEqual(self.show()['next_step'], 3)
        self.write(self.state / 'active.json', dict(current=self.active))
        self.write(self.state / 'staged.json', dict(generation=self.staged))
        staged = dict(generation=self.staged, build_id='test-1', build=self.build,
                      staged_from_generation=self.active, state='staged')
        meta = self.state / 'generations' / self.staged / 'deployment.json'
        self.write(meta, staged)
        self.assertEqual(self.show()['next_step'], 4)
        self.write(meta, dict(staged, state='checked'))
        self.assertEqual(self.show()['next_step'], 5)
        self.write(meta, dict(staged, stale_database=True))
        self.assertEqual(self.show()['next_step'], 3)
        self.write(self.state / 'active.json', dict(current=self.staged))
        self.assertEqual(self.show()['next_step'], 0)
        self.write(self.input / 'source-identity.json', dict(self.identity, commit='2' * 40))
        self.assertEqual(self.show()['next_step'], 2)

    def test_zip_identity_old_deployment_and_malformed_receipts(self):
        self.write(self.state / 'source-build/server/android-build.json', self.build)
        self.write(self.input / 'source-identity.json', dict(origin='Imported ZIP', snapshot_id='other'))
        self.assertEqual(self.show()['next_step'], 2)
        self.write(self.input / 'source-identity.json', {})
        (self.input / 'source-report.txt').write_text('Source: LandSandBoat/server @ ' + '8' * 40 + '\n')
        self.assertEqual(self.show()['next_step'], 3)
        self.write(self.state / 'active.json', dict(current=self.active))
        self.write(self.state / 'generations' / self.active / 'deployment.json',
                   dict(generation=self.active, expected_client='older', selected_source=self.identity))
        info = self.show()
        self.assertIsNone(info['installed']['solo_world'])
        self.assertEqual(info['installed']['expected_client'], 'older')
        (self.state / 'source-build/server/android-build.json').write_text('{')
        self.assertEqual(self.show()['next_step'], 2)
        (self.src / 'CMakeLists.txt').unlink()
        self.assertEqual(self.show()['next_step'], 1)

    def test_workspace_checks_the_builds_own_key_without_creating_files(self):
        with patch('incremental.configuration', return_value={'toolchain': 'current'}):
            result = self.show()
            self.assertEqual(result['workspace']['state'], 'missing')
            self.assertEqual(list(self.state.iterdir()), [])
            directory = self.state / 'source-build/incremental'
            cache = directory / 'server/build/CMakeCache.txt'
            cache.parent.mkdir(parents=True)
            cache.write_text('saved')
            self.write(directory / 'configuration.json', {'toolchain': 'old'})
            self.assertEqual(self.show()['workspace']['state'], 'reset')
            self.write(directory / 'configuration.json', {'toolchain': 'current'})
            self.assertEqual(self.show()['workspace']['state'], 'reusable')
            marker = directory / 'interrupted'
            marker.touch()
            self.assertEqual(self.show()['workspace']['state'], 'reset')
            self.assertTrue(marker.exists())
            self.assertEqual(cache.read_text(), 'saved')

    def test_runs_ordered_installer_on_disposable_files_and_reports_conflicts(self):
        assets = self.home / 'fixture-assets'
        for name in preview.solo_world.MODULES:
            (assets / 'modules' / name).mkdir(parents=True)
            (assets / 'modules' / name / 'entry.lua').write_text('return true\n')
        (assets / 'patches').mkdir()
        patches = ('one.patch', 'two.patch')
        for filename, original, replacement in zip(patches, ['first', 'middle'], ['middle', 'last']):
            (assets / 'patches' / filename).write_text(
                'diff --git a/src/input.cpp b/src/input.cpp\n--- a/src/input.cpp\n'
                '+++ b/src/input.cpp\n@@ -1 +1 @@\n-' + original + '\n+' + replacement + '\n')
        file = self.src / 'src/input.cpp'
        file.write_text('first\n')
        with patch.multiple(preview.solo_world, ASSETS=assets, PATCHES=patches):
            def snapshot():
                return {p.relative_to(self.src): (hashlib.sha256(p.read_bytes()).digest() if p.is_file() else None,
                                                   p.stat().st_mtime_ns) for p in self.src.rglob('*')}
            original = snapshot()
            self.assertEqual(self.show(True)['patches']['checked'], 2)
            self.assertEqual(self.show(True)['patches']['state'], 'compatible')
            self.assertEqual(snapshot(), original)
            (file.parent / 'separate.cpp').write_text('independent')
            file.write_text('local conflict\n')
            result = self.show(True)
            self.assertEqual((result['next_step'], result['patches']['checked']), (1, 0))
            self.assertIn('one.patch', result['patches']['message'])
            file.write_text('first\n')
            module = self.src / 'modules/handheld_squad'
            module.mkdir()
            (module / 'entry.lua').write_text('my local edit\n')
            result = self.show(True)
            self.assertEqual((result['patches']['state'], result['patches']['checked']), ('incompatible', 2))
            self.assertEqual((module / 'entry.lua').read_text(), 'my local edit\n')
            self.assertEqual(self.show()['patches']['state'], 'disabled')


if __name__ == '__main__':
    unittest.main()
