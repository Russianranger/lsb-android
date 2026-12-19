"""Time real managed server starts, cold and warm, for one or more startup choices.

  python3 startup_benchmark.py TOOLS BUILD MESHES OUTPUT [RUNS] [CHOICE...]

TOOLS is a release's server folder and BUILD its finished Step 2, or a patched source
tree with the five programs in it. MESHES holds navmeshes and ximeshes. A CHOICE is
"default", "receipt", "read-ahead-2" or "read-ahead-4". Run as root in a disposable
container. Every start uses the supervisor's own checks, readiness tests and stop.

The programs may be built for this machine's processor, so the numbers compare choices
with each other. They say nothing about a handheld. Where a container cannot empty the
file cache itself, LSB_DROP_CACHES names a file: this creates it, and a helper outside
empties the cache and removes the file.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

import solo_upgrade_rehearsal as rehearsal
from solo_upgrade_rehearsal import LOGS, RUN, STATE

CHOICES = {'default': {}, 'receipt': dict(mesh_receipt=1), 'read-ahead-2': dict(read_ahead=2), 'read-ahead-4': dict(read_ahead=4)}
WORKER = '''
import sys, types
from pathlib import Path
sys.dont_write_bytecode = True
tools, machine = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(tools))
text = (tools / 'manager.py').read_text()
assert text.count("'little')!=183") == 1
manager = types.ModuleType('manager')
manager.__file__ = str(tools / 'manager.py')
sys.modules['manager'] = manager
# The same checks, for the processor of this machine.
exec(compile(text.replace("'little')!=183", "'little')!=" + machine), manager.__file__, 'exec'), manager.__dict__)
try:
    manager.main()
finally:
    manager.stop_children()
'''


def empty_cache():
    os.sync()
    try:
        Path('/proc/sys/vm/drop_caches').write_text('3')
    except OSError:
        request = Path(os.environ['LSB_DROP_CACHES'])
        request.touch()
        while request.exists():
            time.sleep(.1)


def start(tools, cold):
    if cold:
        empty_cache()
    (RUN / 'status.json').unlink(missing_ok=True)
    (RUN / 'stop').unlink(missing_ok=True)
    (RUN / 'request.json').write_text(json.dumps(dict(action='start')))
    with (LOGS / 'benchmark.log').open('ab') as output:
        begun = time.monotonic()
        process = subprocess.Popen([sys.executable, '-c', WORKER, str(tools), {'x86_64': '62', 'aarch64': '183'}[platform.machine()]], stdout=output, stderr=output)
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


def main(tools, build, meshes, output, runs='3', *choices):
    tools = Path(tools).resolve()
    assert os.geteuid() == 0 and not (STATE / 'active.json').exists(), 'Use a disposable container without a world'
    rehearsal.deploy(tools, rehearsal.Build(build), 'fresh', '0000-benchmark')
    shutil.rmtree(STATE / 'source-build')
    generation = rehearsal.active()['current']
    for name in ('navmeshes', 'ximeshes'):
        target = STATE / 'generations' / generation / 'server' / name
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(Path(meshes) / name, target, ignore=shutil.ignore_patterns('.git*'))
    # The first start of a new world also creates its clocks and market.
    rehearsal.wait_for_ports()
    start(tools, False)
    results = []
    for number in range(int(runs)):
        for choice in choices or ('default',):
            (STATE / 'solo-rules.json').write_text(json.dumps(dict(generation=generation, values=CHOICES[choice])))
            if CHOICES[choice].get('mesh_receipt') and not number:
                start(tools, False)
            for cold in (True, False):
                if tools != rehearsal.NEW_TOOLS:
                    rehearsal.wait_for_ports()  # 0.8.8 cannot restart at once.
                result = dict(choice=choice, run=number + 1, **start(tools, cold))
                results.append(result)
                print(json.dumps({key: result[key] for key in ('choice', 'run', 'cold', 'ready_seconds', 'stop_seconds')}), flush=True)
                Path(output).write_text(json.dumps(results, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:])
