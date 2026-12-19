"""Time real managed server starts, cold and warm, for one or more startup choices.

  python3 startup_benchmark.py TOOLS TREE PROGRAMS NAVMESHES XIMESHES OUTPUT [RUNS] [CHOICE...]

TOOLS is a release's server folder, TREE its patched source, PROGRAMS a folder with
the five built server programs. A CHOICE is "default", "receipt", "read-ahead-2" or
"read-ahead-4". Run as root in a disposable container. It uses the supervisor's own
start, readiness checks and stop. Programs may be built for the host's processor, so
the numbers compare choices with each other and say nothing about a handheld.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

STATE, RUN, LOGS = Path('/state'), Path('/server-run'), Path('/server-logs')
CHOICES = {'default': {}, 'receipt': dict(mesh_receipt=1), 'read-ahead-2': dict(read_ahead=2), 'read-ahead-4': dict(read_ahead=4)}
WORKER = '''
import json, sys
from pathlib import Path
sys.dont_write_bytecode = True
tools, host = sys.argv[1:3]
sys.path.insert(0, tools)
import types
text = (Path(tools) / 'manager.py').read_text()
assert text.count("'little')!=183") == 1
manager = types.ModuleType('manager')
manager.__file__ = str(Path(tools) / 'manager.py')
sys.modules['manager'] = manager
# The same checks for the processor this machine has.
exec(compile(text.replace("'little')!=183", "'little')!=" + host), manager.__file__, 'exec'), manager.__dict__)
manager.validate_jemalloc = lambda root, programs=None: {}
try:
    manager.main()
finally:
    manager.stop_children()
'''


def act(tools, action, wait=True, **request):
    for folder in (STATE, RUN, LOGS):
        folder.mkdir(parents=True, exist_ok=True)
    (RUN / 'stop').unlink(missing_ok=True)
    (RUN / 'request.json').write_text(json.dumps(dict(request, action=action)))
    output = (LOGS / 'benchmark.log').open('ab')
    process = subprocess.Popen([sys.executable, '-c', WORKER, str(tools), {'x86_64': '62', 'aarch64': '183'}[platform.machine()]], stdout=output, stderr=output)
    output.close()
    if not wait:
        return process
    assert process.wait(timeout=1800) == 0, (LOGS / 'benchmark.log').read_text(errors='replace')[-3000:]


def prepare(tools, tree, programs, meshes):
    root = STATE / 'source-build/server'
    shutil.copytree(tree, root, symlinks=True)
    for name, source in meshes.items():
        target = root / name
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns('.git*'))
    for path in Path(programs).iterdir():
        shutil.copy2(path, root / path.name)
    receipt = """
import json, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import manager, solo_world
root = Path(sys.argv[2])
manager.atomic(root / 'android-build.json', dict(state='passed', allocator='jemalloc', solo_world=solo_world.FORMAT, build_id='0000-bench', binaries={}, source=manager.source_info(root),
    content_sha256=manager.tree_fingerprint(root), content_fingerprint_version=manager.PAYLOAD_FINGERPRINT_VERSION))
"""
    subprocess.run([sys.executable, '-c', receipt, str(tools), str(root)], check=True)
    act(tools, 'stage-build', build_id='0000-bench', database_mode='fresh', database='xidb')
    generation = json.loads((STATE / 'staged.json').read_text())['generation']
    for action in ('check-staged', 'deploy-staged'):
        act(tools, action, build_id='0000-bench', generation=generation)
    shutil.rmtree(STATE / 'source-build')
    return generation


def start(tools, cold):
    if cold:
        os.sync()
        Path('/proc/sys/vm/drop_caches').write_text('3')
    (RUN / 'status.json').unlink(missing_ok=True)
    begun = time.monotonic()
    process = act(tools, 'start', wait=False)
    while True:
        time.sleep(.1)
        assert process.poll() is None, (LOGS / 'benchmark.log').read_text(errors='replace')[-3000:]
        try:
            if json.loads((RUN / 'status.json').read_text())['phase'] == 'running':
                break
        except (OSError, ValueError, KeyError):
            continue
    ready = time.monotonic() - begun
    time.sleep(3)
    (RUN / 'stop').touch()
    stopping = time.monotonic()
    process.wait(timeout=900)
    result = dict(cold=cold, ready_seconds=round(ready, 1), stop_seconds=round(time.monotonic() - stopping, 1))
    try:
        result['timing'] = json.loads((LOGS / 'startup-timing.json').read_text())['starts'][0]
    except (OSError, ValueError, KeyError):
        pass  # Releases before 0.9.0 keep no summary.
    return result


def main(tools, tree, programs, navmeshes, ximeshes, output, runs='3', *choices):
    assert os.geteuid() == 0 and not (STATE / 'active.json').exists(), 'Use a disposable container without a world'
    generation = prepare(tools, tree, programs, dict(navmeshes=navmeshes, ximeshes=ximeshes))
    results = []
    # The first start of a new world also creates its tables and clocks.
    start(tools, False)
    for number in range(int(runs)):
        for choice in choices or ('default',):
            (STATE / 'solo-rules.json').write_text(json.dumps(dict(generation=generation, values=CHOICES[choice])))
            if choice == 'receipt' and not number:
                start(tools, False)
            for cold in (True, False):
                result = dict(choice=choice, run=number + 1, **start(tools, cold))
                results.append(result)
                print(json.dumps({key: result[key] for key in ('choice', 'run', 'cold', 'ready_seconds', 'stop_seconds')}), flush=True)
                Path(output).write_text(json.dumps(results, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:])
