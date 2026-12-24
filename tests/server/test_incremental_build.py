"""Count actual compiler and linker calls across consecutive Step 2 builds."""
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location(
    'incremental_manager', Path(__file__).resolve().parents[2] / 'server/manager.py')
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)

CMAKE = '''
    cmake_minimum_required(VERSION 3.24)
    project(incremental_fixture LANGUAGES C CXX)
    set_property(GLOBAL PROPERTY RULE_LAUNCH_COMPILE "${CMAKE_SOURCE_DIR}/tools/record.py compile")
    set_property(GLOBAL PROPERTY RULE_LAUNCH_LINK "${CMAKE_SOURCE_DIR}/tools/record.py link")
    foreach(service xi_world xi_search xi_map xi_connect)
        add_executable(${service} src/${service}.cpp)
        if(NOT OUTPUT_IN_BUILD_ONLY)
            add_custom_command(TARGET ${service} POST_BUILD COMMAND ${CMAKE_COMMAND} -E
                copy_if_different "$<TARGET_FILE:${service}>" "${CMAKE_SOURCE_DIR}/${service}")
        endif()
    endforeach()
    if(EXISTS "${CMAKE_SOURCE_DIR}/src/profile/CMakeLists.txt")
        add_subdirectory(src/profile)
    endif()
'''

# This runs for real actions, separately from configure probes or Make/Ninja
# saying that they have visited an up-to-date target.
RECORDER = '''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path
kind, command, *args = sys.argv[1:]
name = (Path(next(a for a in args if a.endswith('.cpp'))).name if kind == 'compile'
        else Path(args[args.index('-o') + 1]).name)
with open(os.environ['BUILD_ACTION_LOG'], 'a') as out:
    out.write(json.dumps([kind, name]) + '\\n')
os.execvp(command, [command, *args])
'''


@unittest.skipUnless(all(shutil.which(tool) for tool in ('cmake', 'g++', 'gcc', 'readelf')),
                     'requires CMake, GNU C++, and readelf')
class IncrementalBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(mock.patch.multiple(
            manager, STATE=self.root/'state', RUN=self.root/'run', LOGS=self.root/'logs',
            INPUT=self.root/'source'))
        for directory in (manager.STATE, manager.RUN, manager.LOGS, manager.INPUT):
            directory.mkdir()
        self.source = manager.INPUT / 'server'
        for name in ('src', 'sql', 'settings', 'tools', 'scripts'):
            (self.source / name).mkdir(parents=True)
        self.write('sql/test.sql', 'SELECT 1;\n')
        self.write('settings/login.lua', "CLIENT_VER = '30260904_1',\n")
        self.write('scripts/example.lua', 'return 1\n')
        self.write('tools/record.py', RECORDER).chmod(0o755)
        self.write('src/revision.h', '#define REVISION 1\n')
        for name in manager.PROCESSES:
            source = ('#include "revision.h"\nint main() { return REVISION; }\n'
                      if name in ('xi_map', 'xi_search') else 'int main() { return 0; }\n')
            self.write('src/' + name + '.cpp', source)
        self.write('CMakeLists.txt', textwrap.dedent(CMAKE))
        self.calls = self.root / 'actions.jsonl'
        self.calls.touch()

        # Production targets gcc-15 + ARM64. Use the host's native GNU
        # compiler and real shared jemalloc so the fixture runs offline on x86 too.
        bin_dir = self.root/'bin'
        bin_dir.mkdir()
        for expected, fallback in [('g++-15', 'g++'), ('gcc-15', 'gcc')]:
            (bin_dir / expected).symlink_to(shutil.which(expected) or shutil.which(fallback))
        libraries = list(Path('/usr/lib').glob('*-linux-gnu/libjemalloc.so.2'))
        if not libraries:
            self.skipTest('requires the shared jemalloc runtime')
        (bin_dir / 'libjemalloc.so').symlink_to(libraries[0])
        self.enterContext(mock.patch.dict(os.environ, {
            'PATH': str(bin_dir) + os.pathsep + os.environ['PATH'],
            'CMAKE_LIBRARY_PATH': str(bin_dir), 'BUILD_ACTION_LOG': str(self.calls)}))
        # This project has no Python packages. Create the real venv without
        # using the distribution's optional ensurepip package.
        original = manager.command
        def command(args, **kwargs):
            if args[:3] == ['/usr/bin/python3', '-m', 'venv']:
                args = [*args[:3], '--without-pip', *args[3:]]
            return original(args, **kwargs)
        self.enterContext(mock.patch.object(manager, 'command', side_effect=command))
        # Verify true object reuse even on hosts that have ccache installed.
        self.enterContext(mock.patch.object(
            manager, 'compiler_cache', return_value=([], None, {'enabled': False})))
        if platform.machine() not in ('arm64', 'aarch64'):
            self.enterContext(mock.patch.object(manager, 'validate_binaries'))
        self.addCleanup(manager.stop_children)
        self.payload = manager.STATE/'source-build/server'
        self.commit = 0

    def write(self, relative, text):
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def build(self, *, jobs=2, **more):
        self.commit += 1
        request = dict(jobs=jobs, source_identity={'commit': '%040x' % self.commit}, **more)
        return manager.build_source(request)

    def check_build(self, compiled=(), linked=(), **options):
        self.calls.write_text('')
        try:
            self.build(**options)
        except Exception as error:
            log = manager.LOGS / 'operation.log'
            self.fail(f'{error}\n{log.read_text()[-5000:] if log.exists() else ""}')
        events = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertCountEqual([name for action, name in events if action == 'compile'],
                              [name + '.cpp' for name in compiled])
        self.assertCountEqual([name for action, name in events if action == 'link'], linked)
        status = json.loads((manager.RUN/'status.json').read_text())
        self.assertEqual(status['phase'], 'build_ready')
        _, receipt = manager.load_build(status['build']['build_id'])
        self.assertEqual(receipt['selected_source']['commit'], '%040x' % self.commit)
        self.assertCountEqual(receipt['incremental']['rebuilt_programs'], linked)
        return receipt

    def test_source_data_and_header_updates_follow_compiler_dependencies(self):
        services = manager.PROCESSES
        cold = self.check_build(services, services)
        self.assertEqual(cold['incremental']['mode'], 'first')

        # A new fetched snapshot can have new mtimes and SHA, yet identical files.
        for path in self.source.rglob('*'):
            if path.is_file():
                path.touch()
        warm = self.check_build(jobs=1)
        self.assertEqual(warm['incremental']['mode'], 'incremental')

        self.write('scripts/example.lua', 'return 2\n')
        (self.source/'sql/test.sql').rename(self.source/'sql/renamed.sql')
        self.write('xi_map', 'obsolete imported binary')
        self.check_build()
        self.assertEqual((self.payload/'scripts/example.lua').read_text(), 'return 2\n')
        self.assertTrue((self.payload/'sql/renamed.sql').is_file())
        self.assertFalse((self.payload/'sql/test.sql').exists())

        changed = self.source/'src/xi_world.cpp'
        before = changed.stat()
        changed.write_text(changed.read_text().replace('return 0', 'return 7'))
        os.utime(changed, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.check_build(['xi_world'], ['xi_world'])
        self.assertEqual(subprocess.run([self.payload/'xi_world']).returncode, 7)

        self.write('src/revision.h', '#define REVISION 4\n')
        self.check_build(['xi_map', 'xi_search'], ['xi_map', 'xi_search'])
        self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 4)
        clean = self.check_build(services, services, clean_build=True)
        self.assertEqual(clean['incremental']['mode'], 'clean')

    def test_solo_overlay_change_and_removal_use_effective_source(self):
        import solo_world
        self.check_build(manager.PROCESSES, manager.PROCESSES)
        lua = 'return 1'
        def install_overlay(root):
            (root/'scripts/solo.lua').write_text(lua)
            (root/'src/xi_map.cpp').write_text('int main() { return 27; }\n')
        # The production installer requires a complete upstream tree. Use the
        # same installer entry point with just two files in this small fixture.
        with mock.patch.object(solo_world, 'install', side_effect=install_overlay):
            self.check_build(['xi_map'], ['xi_map'], solo_world=True)
            self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 27)
            lua = 'return 2'
            receipt = self.check_build(solo_world=True)
            self.assertEqual(receipt['solo_world'], solo_world.FORMAT)
            self.assertEqual((self.payload/'scripts/solo.lua').read_text(), lua)
        self.check_build(['xi_map'], ['xi_map'], solo_world=False)
        self.assertFalse((self.payload/'scripts/solo.lua').exists())
        self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 1)

    def test_upstream_cmake_option_default_changes_only_its_native_consumer(self):
        options = textwrap.dedent('''
            option(NEW_MAP_RULE "Enable a new map rule" OFF)
            target_compile_definitions(xi_map PRIVATE NEW_MAP_RULE=$<BOOL:${NEW_MAP_RULE}>)
        ''')
        cmake_file = self.source/'CMakeLists.txt'
        upstream = cmake_file.read_text()
        cmake_file.write_text(upstream + options)
        self.write('src/xi_map.cpp', 'int main() { return NEW_MAP_RULE; }\n')
        self.check_build(manager.PROCESSES, manager.PROCESSES)
        self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 0)

        cmake_file.write_text(upstream + options.replace('rule" OFF', 'rule" ON'))
        self.check_build(['xi_map'], ['xi_map'])
        self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 1)
        self.check_build()

    def test_incompatible_compiler_flags_reconfigure_before_reusing_objects(self):
        self.write('src/xi_world.cpp', '#ifndef GLOBAL_REV\n#define GLOBAL_REV 0\n#endif\n'
                   'int main() { return GLOBAL_REV; }\n')
        self.check_build(manager.PROCESSES, manager.PROCESSES)
        with mock.patch.dict(os.environ, {'CXXFLAGS': '-DGLOBAL_REV=31'}):
            rebuilt = self.check_build(manager.PROCESSES, manager.PROCESSES)
            self.assertEqual(rebuilt['incremental']['mode'], 'clean')
            self.assertEqual(subprocess.run([self.payload/'xi_world']).returncode, 31)
            self.check_build()

    def test_retired_profile_and_relocated_binaries(self):
        self.write('src/profile/CMakeLists.txt', 'add_executable(xi_profile xi_profile.cpp)\n')
        self.write('src/profile/xi_profile.cpp', 'int main() { return 0; }\n')
        receipt = self.check_build(manager.ALL_PROCESSES, manager.ALL_PROCESSES)
        self.assertIn('xi_profile', receipt['binaries'])
        shutil.rmtree(self.source/'src/profile')
        # An old root copy from the prior POST_BUILD must never take priority
        # when a revision starts emitting executables only under build/bin.
        cmake_file = self.source/'CMakeLists.txt'
        cmake_file.write_text(cmake_file.read_text().replace('foreach(service',
            'set(OUTPUT_IN_BUILD_ONLY ON)\nset(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")\nforeach(service',
            1))
        self.write('src/xi_connect.cpp', 'int main() { return 23; }\n')
        receipt = self.check_build(['xi_connect'], manager.PROCESSES)
        self.assertEqual(set(receipt['binaries']), set(manager.PROCESSES))
        self.assertFalse((self.payload/'xi_profile').exists())
        self.assertEqual(subprocess.run([self.payload/'xi_connect']).returncode, 23)

    def test_failed_compile_preserves_active_world_and_fixed_retry(self):
        previous = self.check_build(manager.PROCESSES, manager.PROCESSES)
        active = manager.STATE/'active.json'
        active.write_text('{"current":"playing"}')
        self.write('src/xi_search.cpp', 'this update does not compile\n')
        with self.assertRaises(RuntimeError):
            self.build()
        self.assertEqual(active.read_text(), '{"current":"playing"}')
        self.assertEqual(json.loads((manager.LOGS/'build-report.json').read_text())['state'], 'failed')
        manager.load_build(previous['build_id'])
        self.write('src/xi_search.cpp', 'int main() { return 19; }\n')
        fixed = self.check_build(['xi_search'], ['xi_search'])
        self.assertNotEqual(previous['build_id'], fixed['build_id'])
        self.assertEqual(subprocess.run([self.payload/'xi_search']).returncode, 19)

    def test_enum_codegen_retains_live_outputs_and_removes_retired_definitions(self):
        # Match LandSandBoat's stamp gate and write-if-changed behavior.
        # The upstream generator cannot see that an input has been deleted.
        self.write('tools/codegen/generate.py', textwrap.dedent('''
            from pathlib import Path
            import sys
            build = Path(sys.argv[1])
            sources = list(Path('data/enums').glob('*.yaml'))
            stamp = build/'generated/.enum_codegen.stamp'
            if stamp.exists() and all(p.stat().st_mtime <= stamp.stat().st_mtime for p in sources):
                sys.exit(0)
            for path in sources:
                name = path.stem
                value = path.read_text().strip()
                outputs = [(build/f'generated/data/enums/{name}.h', f'#define {name} {value}'),
                           (Path(f'scripts/enum/{name}.codegen.lua'), f'return {value}')]
                for dest, data in outputs:
                    if not dest.exists() or dest.read_text() != data:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_text(data)
            stamp.touch()
        '''))
        self.write('scripts/enum/static.lua', 'return {}\n')
        self.write('data/enums/FIELD.yaml', '7\n')
        self.write('data/enums/RETIRED.yaml', '8\n')
        self.write('src/xi_map.cpp', '#include "FIELD.h"\nint main() { return FIELD; }\n')
        with (self.source/'CMakeLists.txt').open('a') as cmake:
            cmake.write(textwrap.dedent('''
                if(NOT EXISTS "${CMAKE_BINARY_DIR}/generated/.enum_codegen.stamp")
                    execute_process(COMMAND "${Python_EXECUTABLE}" tools/codegen/generate.py
                        "${CMAKE_BINARY_DIR}" WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}" COMMAND_ERROR_IS_FATAL ANY)
                endif()
                add_custom_target(enum_codegen COMMAND "${Python_EXECUTABLE}"
                    tools/codegen/generate.py "${CMAKE_BINARY_DIR}" WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
                add_dependencies(xi_map enum_codegen)
                target_include_directories(xi_map PRIVATE "${CMAKE_BINARY_DIR}/generated/data/enums")
            '''))
        self.check_build(manager.PROCESSES, manager.PROCESSES)
        self.check_build()
        self.assertEqual((self.payload/'scripts/enum/FIELD.codegen.lua').read_text(), 'return 7')
        self.assertTrue((self.payload/'scripts/enum/RETIRED.codegen.lua').is_file())
        self.write('data/enums/FIELD.yaml', '9\n')
        (self.source/'data/enums/RETIRED.yaml').unlink()
        self.check_build(['xi_map'], ['xi_map'])
        self.assertFalse((self.payload/'scripts/enum/RETIRED.codegen.lua').exists())
        self.assertEqual((self.payload/'scripts/enum/FIELD.codegen.lua').read_text(), 'return 9')
        self.assertEqual(subprocess.run([self.payload/'xi_map']).returncode, 9)


class BuildPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / 'source-build'
        self.workspace.mkdir()
        self.published = self.workspace / 'server'
        self.pending = self.workspace / 'pending'
        for folder, receipt in [(self.published, 'old'), (self.pending, 'new')]:
            folder.mkdir()
            (folder / 'receipt').write_text(receipt)

    def test_second_builder_cannot_discard_first_build_in_progress(self):
        import incremental
        with incremental.workspace_lock(self.workspace):
            with self.assertRaisesRegex(RuntimeError, 'already running'):
                with incremental.workspace_lock(self.workspace):
                    self.fail('Second builder acquired the same workspace')
            self.assertEqual((self.pending/'receipt').read_text(), 'new')
        with incremental.workspace_lock(self.workspace):
            self.assertTrue(self.pending.is_dir())

    def test_publish_error_restores_completed_build(self):
        import incremental
        rename = Path.rename
        def fail_new_publish(path, destination):
            if path == self.pending:
                raise OSError('rename failed')
            return rename(path, destination)
        with mock.patch.object(Path, 'rename', fail_new_publish):
            with self.assertRaisesRegex(OSError, 'rename failed'):
                incremental.publish(self.workspace)
        self.assertEqual((self.published/'receipt').read_text(), 'old')

    def test_recovery_at_either_publish_rename_keeps_a_complete_payload(self):
        import incremental
        previous = self.workspace / 'previous'
        self.published.rename(previous)
        incremental.recover(self.workspace)
        self.assertEqual((self.published/'receipt').read_text(), 'old')
        self.assertFalse(self.pending.exists())

        self.published.rename(previous)
        self.published.mkdir()
        (self.published/'receipt').write_text('new')
        incremental.recover(self.workspace)
        self.assertEqual((self.published/'receipt').read_text(), 'new')
        self.assertFalse(previous.exists())


if __name__ == '__main__':
    unittest.main()
