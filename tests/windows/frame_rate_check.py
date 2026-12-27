"""The frame rate control against a model of the client's pacer. The model comes
from public documentation, not from game files: docs/frame-rate-0.10.0.md."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'runtime'))
import frame_rate

PHASE = re.compile(r'^LSB_RATE phase=(\d+) fps=([\d.]+) world=([\d.]+) shortest=([\d.]+) longest=([\d.]+) step=(\d+) divisor=(\d+) target=(\d) hold=(\d)', re.M)


def run_case(source, folder, name):
    """Returns what the model saw, and the report as the launcher reads it."""
    shared = Path(folder)/(name+'.bin')
    shared.write_bytes(bytes(frame_rate.SIZE))
    result = subprocess.run([str(source/'frame-rate-check.exe'), '-' if name == 'old' else str(shared), name],
                            capture_output=True, text=True, timeout=180)
    print('['+name+']\n'+result.stdout.strip())
    phases = [dict(fps=float(m[2]), world=float(m[3]), shortest=float(m[4]), longest=float(m[5]), step=int(m[6]), divisor=int(m[7]), target=int(m[8]), hold=int(m[9]))
              for m in PHASE.finditer(result.stdout)]
    data = None if name == 'old' else frame_rate.snapshot(shared)
    return result, phases, frame_rate.analyse(data) if data else {}


def test_frame_rate(source, check, poll_limit_us=2600):
    with tempfile.TemporaryDirectory(prefix='lsb-rate-') as folder:
        def case(name):
            return run_case(source, folder, name)
        # The model without the control shows the problem that the control solves.
        _, old, _ = case('old')
        check(old[0]['fps'] < 59.7 and old[1]['world'] < .9 and old[2]['world'] < .75, 'the client alone misses 60 and slows its world below that')

        result, _, _ = case('state')
        check(result.returncode == 0, 'the call keeps every register, the flags, the floating point and the SSE state')

        _, steady, report = case('60')
        check(59.3 < steady[0]['fps'] < 60.7, 'an easy scene runs at 60: %s' % steady[0]['fps'])
        check(all(abs(p['world']-1) < .015 for p in steady), 'the world keeps its speed at 60, 50, 40, with a stall every second, and at 25')
        check(all(p['divisor'] == 0 for p in steady) and report['state'] == 'pacing' and report['world_speed_percent'] > 98.5, 'and the receipt says so')

        _, auto, report = case('auto')
        check([c['target'] for c in report['changes']] == [30, 60] and report['changes'][0]['reason'] == 'too_slow' and report['changes'][1]['reason'] == 'fits_again',
              'automatic mode leaves 60 when it is out of reach and comes back: %s' % report['changes'])
        check(all(abs(p['world']-1) < .015 for p in auto) and auto[2]['target'] == 1, 'without a change of speed in the world')

        _, heat, report = case('heat')
        check([c['reason'] for c in report['changes']] == ['heat', 'fits_again'] and 29.5 < heat[1]['fps'] < 40 and heat[1]['target'] == 0, 'a hot device holds 30 until it has cooled down: %s' % heat[1]['fps'])

        _, live, _ = case('switch')
        check([p['target'] for p in live] == [0, 1, 0, 1] and [p['hold'] for p in live] == [2, 0, 1, 0], 'the lobby stays at 30, and the rate can be changed during play')
        check(all(abs(p['fps']-(60 if p['target'] else 30)) < 1 for p in live), 'at the chosen rate')

        result, _, _ = case('waits')
        waited = {int(a): int(b) for a, b in re.findall(r'worker_us=(\d+) waited_us=(\d+)', result.stdout)}
        check(waited[50] < poll_limit_us and 30000 <= waited[30000] < 34000, 'short waits for a worker are short, long ones end in time: %s' % waited)

        for name, reason in (('no-pacer', 2), ('two-pacers', 2), ('constant', 3), ('no-divisor', 4), ('stranger', 6)):
            result, phases, report = case(name)
            left_alone = re.search(r'refused=(\d).* divisor=(\d)', result.stdout)
            check(left_alone and left_alone.groups() == (str(reason), '2') and report['state'] == 'unavailable' and report['reason'] and
                  all(27.5 < p['fps'] < 31 for p in phases), 'an unknown client keeps its own 30 FPS: '+name)

        result, _, report = case('crash')
        error, noted = report['last_error'], re.search(r'crash expected=1 noted=1 at=([0-9a-f]+)', result.stdout)
        check(noted and result.returncode != 0 and error['errors_seen'] == 2, 'an error changes nothing for the program, expected or not')
        place, start = re.fullmatch(r'loader\+0x([0-9a-f]+)', error['at']), int(noted[1], 16)
        check((error['code'], error['access'], error['near_zero'], error['game_thread']) == ('c0000005', 'write', True, True) and
              place and start <= int(place[1], 16) < start+48, 'the note names the place where the game stopped: %s' % error['at'])
        check(all(re.fullmatch(r'[\w.-]+\+0x[0-9a-f]+', c) for c in error['callers']) and error['callers'][0].startswith('loader+') and
              sum(c.startswith('loader+') for c in error['callers']) >= 2, 'and the calls that led there: %s' % error['callers'])


def run_chores(source, folder, name):
    """What windows/game-chores.h saves, as the test program saw it and as the launcher reads it."""
    shared = Path(folder)/(name+'.bin')
    shared.write_bytes(bytes(frame_rate.SIZE))
    program = 'game-input-check.exe' if name == 'input' else 'game-chores-check.exe'
    result = subprocess.run([str(source/program), str(shared), name], capture_output=True, text=True, timeout=180)
    print('[chores: '+name+']\n'+result.stdout.strip())
    rows = [dict((k, float(v)) for k, v in re.findall(r'(\w+)=([\d.]+)', line)) for line in re.findall(r'^LSB_CHORES (.*)$', result.stdout, re.M)]
    return result.returncode, rows, frame_rate.chores(frame_rate.snapshot(shared))


def test_game_chores(source, check):
    with tempfile.TemporaryDirectory(prefix='lsb-chores-') as folder:
        code, rows, report = run_chores(source, folder, 'network')
        rounds, end = rows[:-1], rows[-1]
        check(code == 0 and rounds[0]['ms'] > 100 and all(r['asked'] == 0 and r['ms'] < 30 for r in rounds[5:]),
              'a regular question about the network no longer stops the game: %s ms, then %s ms' % (rounds[0]['ms'], max(r['ms'] for r in rounds[5:])))
        check(max(r['age_ms'] for r in rounds[5:]) < 3000 and end['helper'] >= 6 and report['network']['refreshed'] >= 6, 'a helper thread keeps the answers fresh')
        check(end['errors'] == 0 and end['echoes'] == 6 and end['large'] == 6, 'refusals come back unchanged, and other requests always go to Windows')

        code, rows, _ = run_chores(source, folder, 'window')
        check(code == 0 and rows[0]['slow'] == 1 and rows[0]['quick'] == 200, 'an expensive window size is asked for once, a cheap one every time')

        code, rows, _ = run_chores(source, folder, 'input')
        check(code == 0 and rows[0]['first'] == 1 and rows[0]['frames'] <= 10 and 5 <= rows[0]['late'] <= 8 and rows[0]['real_waits'] == 3,
              'input is collected once per frame, and real waits stay waits: %s' % rows[0])

        code, rows, report = run_chores(source, folder, 'locks')
        check(code == 0 and rows[0]['overlaps'] == 0 and rows[0]['wrong'] == 0, 'locks of one thread stay locks when a second thread wants them')
        check(rows[0]['left_out'] == 0 and rows[0]['shared'] == 258 and report['locks']['shared'] == rows[0]['rounds']+2, 'and the kernel holds them from then on')
        check(rows[0]['named'] == 0 and rows[0]['opened'] == rows[0]['open'] == rows[0]['twice'] == 258, 'the same goes for one with a name, until there is a second handle')

        code, _, _ = run_chores(source, folder, 'client')
        check(code == 0, 'the same calls work on this system')
