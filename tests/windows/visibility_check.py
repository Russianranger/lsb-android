"""Which characters can be seen, without waiting: windows/visibility.h with the system's own
Windows. The graphics chip is a stand-in, tests/windows/visibility-d3d.c, because these
machines have none; tests/runtime/paced_display.py runs the same model with real pictures."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'runtime'), str(ROOT/'tests/runtime')]
import frame_profile
import frame_rate
import visible_characters


def run_case(source, folder, name):
    """What the test program says, and the report as the launcher reads it."""
    shared = Path(folder)/(name+'.bin')
    shared.write_bytes(bytes(frame_rate.SIZE))
    frames = Path(str(shared)+'.frames')
    frames.write_bytes(bytes(frame_profile.SIZE))
    result = subprocess.run([str(source/'visibility-check.exe'), str(shared), name], capture_output=True, text=True, timeout=180)
    print('[visibility: '+name+']\n'+result.stdout.strip())
    return result.returncode, result.stdout, frame_rate.snapshot(shared), frame_profile.snapshot(frames)


def test_visibility(source, check):
    with tempfile.TemporaryDirectory(prefix='lsb-sight-') as folder:
        for name in visible_characters.CASES:
            code, text, data, _ = run_case(source, folder, name)
            check(code == 0, 'the model of the client ran to its end: '+name)
            visible_characters.judge(name, text, frame_rate.visibility(data), check)
        code, text, data, frames = run_case(source, folder, 'compare')
        check(code == 0 and struct.unpack_from('<I', data, frame_rate.OPTIONS_AT)[0] == 7, 'a recording with both comparisons ran to its end')
        visible_characters.judge_comparison(text, frame_rate.analyse(data)['compared'], frame_profile.analyse(frames), check)
