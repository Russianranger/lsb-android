"""Scratch only, inside the runtime: the client's own code for a visibility check against the hook."""
import json, subprocess, sys, uuid
from pathlib import Path
sys.path.insert(0, '/opt/lsb')
import supervisor, frame_rate
def loop(self):
    for extra in ((), ('attach',)):
        Path('/session/sight.bin').write_bytes(bytes(frame_rate.SIZE))
        r = subprocess.run(self.wine_command('Z:\\bench\\sight\\ffxi-sight.exe', 'Z:\\ffxi', 'Z:\\session\\sight.bin', *extra), env=self.env, cwd='/probe', stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=200, errors='replace')
        print(r.stdout, flush=True); print('=== exit', r.returncode, flush=True)
        if extra: continue
        print('===', json.dumps(frame_rate.visibility(Path('/session/sight.bin').read_bytes())), flush=True)
    raise SystemExit(0)
supervisor.Supervisor.configure_graphics_tuning = loop
for n in ('stop', 'status.json', 'probe.json', 'display.sock'): Path('/session', n).unlink(missing_ok=True)
Path('/session/request.json').write_text(json.dumps({'format': 1, 'engine': 'fex', 'renderer': 'software', 'audio': False, 'session_id': str(uuid.uuid4())}))
supervisor.main()
