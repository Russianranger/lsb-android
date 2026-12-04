"""Run the Android menu file client and the stock map test engine as separate processes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve().parent
JAVA_CLIENT = HERE.parents[1] / 'app/src/main/java/io/github/russianranger/lsb/SquadMenuClient.java'


def run(root, logs, env, db):
    fixture = root / 'scripts/tests/systems/squad_menu_transport.lua'
    shutil.copyfile(HERE / 'solo_menu_transport.lua', fixture)
    report = logs / 'solo-menu-wire.json'
    report.unlink(missing_ok=True)
    engine_log = logs / 'solo-menu-wire.log'
    android_json = os.environ.get('LSB_ANDROID_JSON_JAR', '/usr/share/java/com.android.json.jar')
    with tempfile.TemporaryDirectory(prefix='lsb-menu-wire-') as tmp:
        work = Path(tmp)
        directory = work / 'squad-ui'
        directory.mkdir(mode=0o700)
        # The production APK supplies Android's org.json. Debian/Ubuntu package
        # the same API for running its plain Java client on a host JVM.
        subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main',
                        '-cp', android_json, '-d', str(work), str(JAVA_CLIENT), str(HERE / 'SquadMenuWire.java')],
                       check=True, timeout=90)
        game_env = dict(env, XI_HANDHELD_MENU_DIR=str(directory), LSB_SQUAD_TEST_SIGNALS=str(work))
        with engine_log.open('w') as log:
            proc = subprocess.Popen([str(root / 'xi_test'), '--file', 'squad_menu_transport', '--verbose',
                                     '--output', str(report)], cwd=root, env=game_env, stdout=log,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            try:
                ready = work / 'ready'
                deadline = time.monotonic() + 180
                while not ready.exists():
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(f'Test map did not start the menu fixture. See {engine_log}')
                    time.sleep(0.05)
                # Match TestChar::create in the pinned runner. Publish each Android launch
                # before that test account logs in, just as the on-device launcher does.
                first = int(db.run('SELECT GREATEST(20000000, COALESCE(MAX(id),0)+1) FROM accounts;').strip())
                with (logs / 'solo-menu-android.log').open('w') as client_log:
                    result = subprocess.run(['java', '-cp', os.pathsep.join([str(work), android_json]),
                                             'io.github.russianranger.lsb.SquadMenuWire', str(directory),
                                             str(work), f'TEST_{first}', f'TEST_{first + 1}'],
                                            stdout=client_log, stderr=subprocess.STDOUT, timeout=90)
                if result.returncode != 0:
                    raise RuntimeError(f'Android menu exchange failed. See {logs / "solo-menu-android.log"}')
                if proc.wait(timeout=60) != 0:
                    raise RuntimeError(f'Test server rejected the resulting party state. See {engine_log}')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    results = json.loads(report.read_text())['results']
    tests = results['tests']
    if len(tests) != 1 or Path(tests[0]['filePath']).name != fixture.name or tests[0]['status'] != 'passed':
        raise AssertionError('The native map did not report the Android transport case as passed')
    return results['summary']
