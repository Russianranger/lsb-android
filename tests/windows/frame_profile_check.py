"""The stall profiler on the system's own Windows, with a synthetic game module."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'runtime'))
import frame_profile


def test_frame_profile(source, check):
    with tempfile.TemporaryDirectory(prefix='lsb-frames-') as folder:
        for kind, cause in (('c', 'call'), ('w', 'call'), ('s', 'call'), ('l', 'game_code'), ('g', 'game_code'), ('n', 'no_stalls')):
            shared = Path(folder)/(kind+'.bin')
            shared.write_bytes(bytes(frame_profile.SIZE))
            result = subprocess.run([str(source/'frame-profile-check.exe'), str(shared), kind, '8'], capture_output=True, text=True, timeout=90)
            print(result.stdout.strip())
            check(result.returncode == 0, 'profiled calls keep their results, registers, stack and errors: '+kind)
            report = frame_profile.analyse(frame_profile.snapshot(shared))
            finding = report['finding']
            check(report['errors'] == 0 and report['frames'] >= 100, 'every hook was placed and frames were counted: '+kind)
            if kind == 'n':
                # A shared build machine can hiccup, but never once a second.
                check(report['stalled_frames'] <= 3, 'a steady loop is not reported as stalling')
                continue
            check(finding['cause'] == cause and finding['explains_percent'] >= 70, 'the cause of the stalls is named: '+str(finding))
            if kind in 'lg':
                code = report['busiest_code'][0]
                check(code['after'] == finding['after'] and code['ms_per_stall'] > 40 > 5 > code['ms_per_frame'], 'with the time that the code after that call takes: %s' % code)
            if kind == 's':
                check(finding['worker_call'].endswith('!ReadFile'), 'and the call that its worker was stuck in')
            if kind in 'cws':
                expected = '!WaitForSingleObject' if kind == 'c' else '!Sleep'
                check(finding['call'].endswith(expected) and finding['waits'] and finding['caller'].startswith('FFXiMain+0x'), 'with its caller, relative to the module')
