"""Compile the phone-selected source archive with the real Android backend.

This deliberately starts from GitHub's archive, without Git metadata or mesh
submodules, just like Fetch selected source in the app. After compilation it
starts the profile service and the solo map with isolated databases.
"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
import urllib.request

import solo_source_integration
import solo_map_integration
import source_patch_integration
import sol_key_integration
import accept_loop_integration
import entity_evasion_integration
import profile_accept_integration
import profile_source_integration


REVISION = '6d5a5137024e21602e37032f6e55a682971329be'
EXPECTED_CLIENT = '30260904_1'
ARCHIVE_URL = f'https://github.com/LandSandBoat/server/archive/{REVISION}.tar.gz'
ARTIFACTS = Path('/artifacts')
WORK = Path('/tmp/lsb-real-source-build')
SOURCE = WORK / 'import' / f'server-{REVISION}'
PROFILE_ONLY = os.environ.get('LSB_PROFILE_ONLY') == '1'
SOURCE_BUILD = WORK / 'state/source-build'
STAGING = WORK / 'staging' if PROFILE_ONLY else SOURCE_BUILD / 'incremental/server'
APP_TOOLS = WORK / 'app-server-tools'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def source_fingerprint(root):
    digest = hashlib.sha256()
    count = 0
    for path in sorted(root.rglob('*')):
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode() + b'\0')
            digest.update(sha256(path).encode() + b'\n')
            count += 1
    return dict(sha256=digest.hexdigest(), files=count)


def capture(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, errors='replace',
                            timeout=60, **kwargs)
    return result, result.stdout + result.stderr


def download_archive():
    archive = WORK / 'server.tar.gz'
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(ARCHIVE_URL, headers={'User-Agent': 'LSB-Android-source-build'})
            with urllib.request.urlopen(request, timeout=120) as response, archive.open('wb') as output:
                shutil.copyfileobj(response, output)
            return archive
        except OSError:
            if attempt == 3:
                raise
            time.sleep(attempt * 2)


def runtime_smoke(name):
    # Immediate binding records the executable's allocator resolutions even
    # when the help path does not happen to call every imported malloc-family
    # function. No LD_PRELOAD is used: the executable must link jemalloc itself.
    env = dict(os.environ, LC_ALL='C', LD_DEBUG='bindings', LD_BIND_NOW='1')
    env.pop('LD_PRELOAD', None)
    result = subprocess.run([str(STAGING / name), '--help'], cwd=STAGING,
                            capture_output=True, text=True, errors='replace',
                            timeout=60, env=env)
    (ARTIFACTS / 'logs' / f'{name}-help.txt').write_text(result.stdout)
    (ARTIFACTS / 'logs' / f'{name}-bindings.log').write_text(result.stderr)
    if result.returncode != 0 or 'usage' not in result.stdout.lower():
        raise AssertionError(f'{name} --help did not exit successfully with usage text')
    symbols, symbol_text = capture(['readelf', '--wide', '--dyn-syms', str(STAGING / name)])
    (ARTIFACTS / 'logs' / f'{name}-dynamic-symbols.log').write_text(symbol_text)
    if symbols.returncode:
        raise AssertionError(f'{name}: cannot inspect imported allocation symbols')
    imported = {symbol.split('@')[0] for symbol in re.findall(r'\bUND\s+(\S+)', symbol_text)}
    # C++ executables may import only operator new/delete. In that case their
    # malloc call comes from libstdc++, whose actual loader binding is required.
    bindings = {}
    cxx_bindings = {}
    operators = {}
    allocator_symbols = ('malloc', 'calloc', 'realloc', 'free', 'aligned_alloc', 'posix_memalign')
    for line in result.stderr.splitlines():
        match = re.search(r'binding file (.+?) \[\d+\] to (.+?) \[\d+\]:.*symbol [`\']([^\']+)\'', line)
        if not match:
            continue
        origin, provider, symbol = Path(match.group(1)).name, match.group(2), match.group(3)
        if origin == name:
            if symbol in allocator_symbols:
                bindings[symbol] = provider
            elif re.match(r'^_Z(?:nw|na|dl|da)', symbol):
                operators[symbol] = provider
        elif origin.startswith('libstdc++.so') and symbol in allocator_symbols:
            cxx_bindings[symbol] = provider
    required = imported.intersection(allocator_symbols)
    if required.difference(bindings):
        raise AssertionError(f'{name}: missing loader bindings for imported allocators {sorted(required.difference(bindings))}')
    required_operators = {symbol for symbol in imported if re.match(r'^_Z(?:nw|na|dl|da)', symbol)}
    if required_operators.difference(operators):
        raise AssertionError(f'{name}: missing loader bindings for imported C++ allocation operators')
    incorrect = {symbol: provider for symbol, provider in {**cxx_bindings, **bindings}.items()
                 if Path(provider).name != 'libjemalloc.so.2'}
    # Check both sets independently: one correct binding must not hide another
    # binding of the same symbol from a different originating ELF.
    incorrect.update({'libstdc++:' + symbol: provider for symbol, provider in cxx_bindings.items()
                      if Path(provider).name != 'libjemalloc.so.2'})
    if incorrect:
        raise AssertionError(f'{name}: allocator symbols bound outside jemalloc: {incorrect}')
    wrong_operators = {symbol: provider for symbol, provider in operators.items()
                       if Path(provider).name != 'libjemalloc.so.2' and not Path(provider).name.startswith('libstdc++.so')}
    if wrong_operators:
        raise AssertionError(f'{name}: unexpected C++ allocation providers: {wrong_operators}')
    if 'malloc' not in bindings and 'malloc' not in cxx_bindings:
        raise AssertionError(f'{name}: no direct or libstdc++ malloc binding was recorded')
    return dict(help_exit=result.returncode, direct_allocator_imports=sorted(required),
                allocator_bindings=bindings, cxx_allocator_bindings=cxx_bindings,
                allocation_operator_bindings=operators,
                sha256=sha256(STAGING / name), size=(STAGING / name).stat().st_size)


def preserve_cmake_evidence():
    build = STAGING / 'build'
    destination = ARTIFACTS / 'cmake'
    if not build.exists():
        return
    destination.mkdir(exist_ok=True)
    for path in build.rglob('*'):
        if path.is_file() and path.name in ('CMakeCache.txt', 'CMakeConfigureLog.yaml',
                                            'CMakeOutput.log', 'CMakeError.log',
                                            'link.txt', 'flags.make'):
            target = destination / path.relative_to(build)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def native_outputs(programs):
    """Read actual compiler and linker output timestamps, including cache hits."""
    directory = STAGING / 'build'
    objects = {p.relative_to(directory).as_posix(): p.stat().st_mtime_ns
               for p in directory.rglob('*.o')}
    assert objects, 'Missing native objects after Step 2'
    executables = {}
    for name in programs:
        matches = [p for p in directory.rglob(name) if p.is_file()]
        assert len(matches) == 1, (name, matches)
        executables[name] = matches[0].stat().st_mtime_ns
    return objects, executables


def solo_request():
    return dict(jobs=2, solo_world=True, source_identity=dict(repository='LandSandBoat/server', commit=REVISION))


def load_backend(directory):
    spec = importlib.util.spec_from_file_location('server_backend', directory / 'manager.py')
    backend = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backend)
    backend.LOGS = ARTIFACTS / 'logs'
    backend.RUN = ARTIFACTS / 'run'
    backend.STATE = WORK / 'state'
    backend.STATE.mkdir(exist_ok=True)
    backend.INPUT = SOURCE
    return backend


def upgrade_app_tools():
    # The APK replaces its tools at a stable path. CMake keeps that path for
    # the jemalloc hook, so pointing CMake at two separate checkouts would
    # accidentally test a clean configuration instead of a device upgrade.
    shutil.copytree('/src/out/baseline-0.8.6/server', APP_TOOLS)
    subprocess.run([sys.executable, '-u', __file__, '--seed-0.8.6'], check=True)
    previous = json.loads((SOURCE_BUILD / 'server/android-build.json').read_text())
    assert previous['state'] == 'passed' and previous['solo_world'] == 5
    assert previous['incremental']['mode'] == 'first'
    shutil.rmtree(APP_TOOLS)
    shutil.copytree('/src/server', APP_TOOLS)
    return previous


def incremental_solo_build(backend, programs, previous):
    request = solo_request()
    from update_preview import preview

    # Step 1 keeps its acquisition receipt next to the nested source snapshot.
    selection = SOURCE.parent
    (selection / 'source-identity.json').write_text(json.dumps(request['source_identity']))
    baseline_objects, baseline_links = native_outputs(programs)
    before = preview(selection, backend.STATE, True)
    assert before['built']['solo_world'] == 5 and before['next_step'] == 2, before
    assert before['patches']['state'] == 'compatible' and before['patches']['checked'] == 9, before
    assert before['workspace']['state'] == 'reusable', before
    assert native_outputs(programs) == (baseline_objects, baseline_links)
    backend.build_source(request)
    _, updated = backend.load_build()
    assert updated['selected_source'] == previous['selected_source']
    assert updated['incremental']['mode'] == 'incremental'
    assert updated['solo_world'] == 6 and updated['content_sha256'] != previous['content_sha256']
    original = native_outputs(programs)
    after = preview(selection, backend.STATE, True)
    assert after['next_step'] == 3 and after['built']['build_id'] == updated['build_id'], after
    assert after['workspace']['state'] == 'reusable' and after['selected']['expected_client'] == EXPECTED_CLIENT, after
    assert native_outputs(programs) == original
    (ARTIFACTS / 'logs/update-preview.json').write_text(json.dumps({'before_build': before, 'after_build': after}, indent=2))
    objects, links = original
    assert objects.keys() == baseline_objects.keys()
    rebuilt = sorted(name for name in objects if objects[name] != baseline_objects[name])
    relinked = sorted(name for name in links if links[name] != baseline_links[name])
    upgrade = dict(previous_solo_format=5, updated_solo_format=6,
                   native_objects_reused=len(objects) - len(rebuilt), native_objects_rebuilt=rebuilt,
                   native_targets_relinked=relinked, elapsed_seconds=updated['elapsed_seconds'])
    print('0.8.6 → 0.8.7 Step 2: ' + json.dumps(upgrade), flush=True)
    assert rebuilt == [
        'src/map/CMakeFiles/xi_map_core.dir/guild.cpp.o',
        'src/map/CMakeFiles/xi_map_packets_c2s.dir/packets/c2s/0x0ac_guild_sell.cpp.o',
    ], rebuilt
    assert relinked == ['xi_map'], relinked
    assert updated['incremental']['rebuilt_programs'] == relinked
    for name in programs:
        if name not in relinked:
            assert updated['binaries'][name] == previous['binaries'][name], name
    note = SOURCE / 'scripts/lsb_incremental_probe.lua'
    entry = SOURCE / 'src/profile/main.cpp'
    entry_bytes = entry.read_bytes()
    assert not note.exists()
    try:
        note.write_text('-- Runtime-only update fixture\n')
        backend.build_source(request)
        published, runtime = backend.load_build()
        assert (published / note.relative_to(SOURCE)).read_bytes() == note.read_bytes()
        assert runtime['content_sha256'] != updated['content_sha256']
        assert runtime['binaries'] == updated['binaries']
        assert native_outputs(programs) == original, 'Lua update compiled or relinked native code'
        assert runtime['incremental']['rebuilt_programs'] == []
        with entry.open('ab') as output:
            output.write(b'\nstatic_assert(sizeof(void*) == 8);\n')
        backend.build_source(request)
        published, native = backend.load_build()
        assert (published / entry.relative_to(SOURCE)).read_bytes() == entry.read_bytes()
        objects, links = native_outputs(programs)
        assert objects.keys() == original[0].keys()
        rebuilt = [name for name in objects if objects[name] != original[0][name]]
        relinked = [name for name in links if links[name] != original[1][name]]
        assert len(rebuilt) == 1 and rebuilt[0].endswith('main.cpp.o') and 'profile' in rebuilt[0], rebuilt
        assert relinked == ['xi_profile'], relinked
        assert native['incremental']['rebuilt_programs'] == relinked
        # Upstream generates Lua enums alongside the private compile sources.
        enums = list((STAGING / 'scripts/enum').glob('*.codegen.lua'))
        assert enums and all((published / p.relative_to(STAGING)).read_bytes() == p.read_bytes() for p in enums)
        return published, dict(app_upgrade=upgrade, native_objects=len(objects), lua_objects_rebuilt=0, lua_targets_relinked=[],
                               native_objects_rebuilt=rebuilt, native_targets_relinked=relinked)
    finally:
        note.unlink(missing_ok=True)
        entry.write_bytes(entry_bytes)


def main():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=False)
    for folder in ('logs', 'run'):
        (ARTIFACTS / folder).mkdir(exist_ok=True)
    report = dict(source_repository='LandSandBoat/server', source_revision=REVISION,
                  source_archive_url=ARCHIVE_URL, expected_client=EXPECTED_CLIENT,
                  machine=platform.machine(), status='started', binaries={},
                  build_scope='profile_only' if PROFILE_ONLY else 'all_server_programs')
    backend = None
    started = time.monotonic()
    try:
        if platform.machine() != 'aarch64':
            raise AssertionError('This gate must run natively on Linux ARM64')
        tools_log = []
        for args in (['gcc-15', '--version'], ['g++-15', '--version'], ['cmake', '--version'],
                     ['dpkg-query', '-W', 'libjemalloc2', 'libjemalloc-dev', 'python3']):
            result, output = capture(args)
            tools_log.append('$ ' + ' '.join(args) + '\n' + output)
            if result.returncode:
                raise AssertionError('Toolchain inspection failed: ' + ' '.join(args))
        (ARTIFACTS / 'toolchain.log').write_text('\n'.join(tools_log))
        print(f'Downloading LandSandBoat/server at {REVISION}', flush=True)
        archive = download_archive()
        report['source_archive_sha256'] = sha256(archive)
        with tarfile.open(archive, 'r:gz') as source_archive:
            source_archive.extractall(WORK / 'import', filter='data')
        assert SOURCE.is_dir() and not (SOURCE / '.git').exists(), 'Expected a source-only GitHub archive'
        report['source_without_git'] = True
        before = source_fingerprint(SOURCE)
        report['imported_source'] = before

        previous = None if PROFILE_ONLY else upgrade_app_tools()
        backend = load_backend(Path('/src/server') if PROFILE_ONLY else APP_TOOLS)
        info = backend.source_info(SOURCE)
        report['source_info'] = info
        assert info['expected_client'] == EXPECTED_CLIENT, info
        required = backend.required_programs(SOURCE)
        assert set(required) == {'xi_world', 'xi_search', 'xi_map', 'xi_connect', 'xi_profile'}, required
        programs = ('xi_profile',) if PROFILE_ONLY else required
        assert all(not (SOURCE / name).exists() for name in programs)
        print('Building '+', '.join(programs)+' with two workers', flush=True)
        if PROFILE_ONLY:
            backend.snapshot_source(SOURCE, STAGING, recover_build_binaries=False)
            backend.build(STAGING, 2, targets=programs)
            published = STAGING
        else:
            published, report['incremental_builds'] = incremental_solo_build(backend, programs, previous)
        backend.validate_binaries(published, programs)
        report['backend_build_report'] = json.loads((backend.LOGS / 'build-report.json').read_text())
        assert source_fingerprint(SOURCE) == before, 'Compilation modified the imported source'
        report['imported_source_unchanged'] = True
        # Keep successfully compiled executables even if a later diagnostic
        # probe fails, so that failure can be investigated without recompiling.
        binaries = ARTIFACTS / 'binaries'
        binaries.mkdir()
        for name in programs:
            shutil.copy2(published / name, binaries / name)
            assert sha256(STAGING / name) == sha256(published / name)
            report['binaries'][name] = dict(sha256=sha256(published / name), size=(published / name).stat().st_size)
        report['build_state'] = 'compiled_and_linked'
        # Compilation alone missed the phone's failure while finalizing its
        # receipt: downloaded CPM dependencies can contain legitimate links.
        # Exercise the same payload fingerprint and copy used by build/stage.
        payload = backend.tree_fingerprint(published)
        deployment_copy = WORK / 'deployment-copy'
        backend.snapshot_source(published, deployment_copy, recover_build_binaries=False)
        assert not (deployment_copy / '.cpm-cache').exists(), 'Compiler cache leaked into deployment'
        assert backend.tree_fingerprint(deployment_copy) == payload, 'Built payload changed during staging'
        report['deployment_payload'] = dict(sha256=payload, snapshot_matches=True,
                                            fingerprint_version=backend.PAYLOAD_FINGERPRINT_VERSION)
        errors = {}
        for name in programs:
            print(f'Checking real {name} startup and dynamic allocator binding', flush=True)
            try:
                report['binaries'][name].update(runtime_smoke(name))
            except Exception as error:
                errors[name] = str(error)
                report['binaries'][name]['smoke_error'] = str(error)
        probes = [('profile_accept_lifetimes', profile_accept_integration)]
        if not PROFILE_ONLY:
            probes += [('source_patch_boundaries', source_patch_integration),
                       ('accept_loop_lifetimes', accept_loop_integration),
                       ('entity_evasion', entity_evasion_integration),
                       ('solo_map_startup', solo_map_integration),
                       ('sol_key_lookups', sol_key_integration)]
        for label, probe in probes:
            try:
                report[label] = probe.check(STAGING, ARTIFACTS / 'logs')
            except Exception as error:
                errors[label] = str(error)
                (ARTIFACTS / 'logs' / f'{label}-failure.log').write_text(traceback.format_exc())
        try:
            report['profile_service'] = profile_source_integration.check(
                STAGING, ARTIFACTS / 'logs', WORK / 'profile-service', backend)
        except Exception as error:
            errors['profile_service'] = str(error)
            (ARTIFACTS / 'logs' / 'profile-service-failure.log').write_text(traceback.format_exc())
        if not PROFILE_ONLY:
            try:
                report['solo_world'] = solo_source_integration.check(STAGING)
            except Exception as error:
                errors['solo_world'] = str(error)
                (ARTIFACTS / 'logs' / 'solo-world-failure.log').write_text(traceback.format_exc())
        if errors:
            report['verification_errors'] = errors
            raise AssertionError('Post-build verification failed: ' + json.dumps(errors))
        report['status'] = 'passed'
        built = 'selected-source ARM64 xi_profile compiles and binds' if PROFILE_ONLY else 'all five selected-source ARM64 executables compile and bind'
        print('PASS: '+built+' malloc to jemalloc; '
              'the real profile service accepts authenticated TLS connections on both ports', flush=True)
    except BaseException as error:
        report['status'] = 'failed'
        report['error'] = str(error)
        (ARTIFACTS / 'logs' / 'failure.log').write_text(traceback.format_exc())
        raise
    finally:
        if backend is not None:
            backend.stop_children()
        report['elapsed_seconds'] = round(time.monotonic() - started, 1)
        preserve_cmake_evidence()
        (ARTIFACTS / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
        if (ARTIFACTS / 'binaries').exists():
            shutil.copy2(ARTIFACTS / 'report.json', ARTIFACTS / 'binaries' / 'build-report.json')


if __name__ == '__main__':
    if sys.argv[1:] == ['--seed-0.8.6']:
        # A separate interpreter exits before we install and import the new
        # code, exactly as when the launcher starts a later Step 2 operation.
        backend = load_backend(APP_TOOLS)
        try:
            backend.build_source(solo_request())
        finally:
            backend.stop_children()
    else:
        main()
