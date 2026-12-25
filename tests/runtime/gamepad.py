"""Actual Wine/Box64 DirectInput enumeration and shared input transport."""
import ctypes, json, mmap, os, re
from pathlib import Path
import struct, subprocess, sys, threading, time, uuid
sys.path.insert(0,'/opt/lsb')
from supervisor import Supervisor
from frame_profile import FrameProfile
from frame_rate import FrameRate,analyse,snapshot
library=Path('/opt/lsb/liblsb-gamepad.so')
header=library.read_bytes()[:20]
assert header[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',header,18)[0]==183, 'Gamepad bridge must be ELF64 AArch64'
# This is a native glibc host preload, not an x86 Wine/Box64 guest library.
# Resolve every undefined symbol now to distinguish dependency errors from input errors.
ctypes.CDLL(str(library),mode=os.RTLD_NOW)
print('PASS: packaged ARM64 gamepad bridge loads with all host symbols resolved',flush=True)
session=Path('/session');(session/'stop').unlink(missing_ok=True)
(session/'gamepad-stage').unlink(missing_ok=True)
(session/'gamepad-bridge.json').unlink(missing_ok=True)
(session/'gamepad.bin').write_bytes(bytes(64))
# A valid input file must not start a polling thread in unrelated processes.
# Wine's winedevice.exe host below must still attach and publish all four axes.
subprocess.run([sys.executable,'-c',
    'from pathlib import Path; import time; time.sleep(.1); '
    'assert len(list(Path("/proc/self/task").iterdir()))==1, "gamepad worker started outside Wine HID host"'],
    env=dict(os.environ,LD_PRELOAD=str(library),LSB_GAMEPAD_STATE=str(session/'gamepad.bin')),check=True)
print('PASS: gamepad preload is idle outside Wine HID host',flush=True)
done=False
def write_pad():
    with (session/'gamepad.bin').open('r+b') as f,mmap.mmap(f.fileno(),64) as m:
        count=0
        while not done:
            try:stage=int((session/'gamepad-stage').read_text())
            except (OSError,ValueError):stage=-1
            # Start neutral. Wine's HID report is created asynchronously after
            # SDL attachment; a button held before enumeration has no new edge.
            # Stage 3 stops the heartbeat after stage 2 proves a fresh press.
            if stage==3:
                time.sleep(.02);continue
            count+=2;stamp=int(time.monotonic()*1000)
            m[4:8]=struct.pack('<I',count-1)
            buttons,hat=(1,3) if stage in (0,2) else (0,0)
            axes=(20000,-18000,12000,-16000) if stage==0 else (-20000,18000,-12000,16000) if stage==2 else (0,0,0,0)
            struct.pack_into('<I',m,0,0x4c534247);struct.pack_into('<IIhhhh',m,8,buttons,hat,*axes)
            struct.pack_into('<Q',m,32,stamp)
            m[4:8]=struct.pack('<I',count);time.sleep(.02)
worker=threading.Thread(target=write_pad,daemon=True);worker.start()
os.environ['LSB_TEST_AUTOCLOSE']='1'
s=Supervisor(dict(format=1,engine=os.environ.get('LSB_TEST_ENGINE','box64'),session_id=str(uuid.uuid4()),renderer='software',audio=False,action='probe',gamepad=True))
try:
    s.start()
    # Geometry needs the live X display; registry-only setup has no windows.
    s.wait(s.spawn(s.wine_command(r'Z:\fixtures\game-window.exe'),'game-window.log'),90,'Synthetic borderless game window checks')
    # The stall profiler's wrappers on every awkward call shape and on the real
    # Direct3D 8 and DirectInput objects, then stalls in the module's own code.
    for kind in ('g','w','s'):
        frames=FrameProfile(s.req['session_id']);shared=frames.prepare()['LSB_FRAME_PROFILE']
        p=s.spawn(s.wine_command(r'Z:\fixtures\frame-profile-check.exe',shared,kind,'8'),'frame-profile-check.log')
        frames.started('frame-profile-check.exe');s.wait(p,150,'Frame profile checks');frames.finish();s.logs[-1].thread.join(3)
        result=re.search(r'^checks 0 0 0 devices ([0-9a-f]+) \1 frames \d+\s*$',Path('/logs/frame-profile-check.log').read_text(errors='replace'),re.M)
        assert result and int(result[1],16)&3==3,'Direct3D 8 or DirectInput behaved differently under the profiler'
        report=json.loads(Path('/logs/frame-profile.json').read_text());report.get('frame_times',{}).pop('data',None)
        print(json.dumps({k:report.get(k) for k in ('state','frames','stalled_frames','fps','finding','stalls','other_threads','kernel','errors','lost')}),flush=True)
        finding,kernel=report['finding'],report['kernel']
        assert not report['errors'] and {'device','input'}<=set(report['state']),report
        if kind=='g':
            assert finding['cause']=='game_code' and kernel['during_stalls']['running_percent']>=50>kernel['other_frames']['running_percent'],(finding,kernel)
        else:
            # The client's own pattern: short sleeps until a worker is done.
            assert finding['call'].endswith('!Sleep') and finding['waits'],finding
            if kind=='w':assert any(n.startswith('game thread') for n in finding.get('busy_meanwhile',())),(finding,kernel)
            else:assert finding['worker_call'].endswith('!ReadFile') and report['other_threads'][0]['caller'].startswith('FFXiMain+0x'),report['other_threads']
    print('PASS: profiled calls keep results, registers, stack and errors on both threads; own code, a busy worker and a stuck one are named',flush=True)
    # The frame rate control inside a translated program: every register is kept, a
    # model of the client's pacer runs at an even 60 with its world at real speed,
    # and waits for a worker thread are short.
    for case in ('state','60','waits'):
        rate=FrameRate(s.req['session_id'],'60');shared=rate.prepare()['LSB_FRAME_RATE']
        s.wait(s.spawn(s.wine_command(r'Z:\fixtures\frame-rate-check.exe',shared,case),'frame-rate-check.log'),150,'Frame rate checks');s.logs[-1].thread.join(3)
        text=Path('/logs/frame-rate-check.log').read_text(errors='replace');print('\n'.join(re.findall(r'^LSB_RATE .*$',text,re.M)),flush=True);report=analyse(snapshot(rate.path));rate.finish()
        if case=='state':assert re.search(r'^LSB_RATE state errors=0 divisor=0 ',text,re.M),'The call changed the state of the program'
        elif case=='60':
            seen=[(float(a),float(b)) for a,b in re.findall(r' fps=([\d.]+) world=([\d.]+)',text)]
            assert len(seen)==5 and seen[0][0]>57 and all(.98<world<1.02 for _,world in seen),seen
            print(json.dumps({k:v for k,v in report.items() if k!='timeline'}),flush=True);assert report['state']=='pacing' and not report['failures'],report
        else:
            waited={int(a):int(b) for a,b in re.findall(r'worker_us=(\d+) waited_us=(\d+)',text)}
            assert waited[50]<900 and 30000<=waited[30000]<34000,waited
    print('PASS: frame rate control keeps every register, an even 60, the speed of the world and short waits',flush=True)
    # Both native host preloads must coexist with the actual DirectInput path.
    s.req['shm_upload']=True;s.configure_upload()
    assert s.state['shm_upload_active'],s.state
    assert str(library) in s.env['LD_PRELOAD'] and 'liblsb-x11-upload.so' in s.env['LD_PRELOAD']
    s.wait(s.spawn(s.wine_command(r'Z:\fixtures\gamepad-check.exe'),'gamepad-check.log'),100,'DirectInput controller checks')
    print('PASS: real Wine virtual controller input and disconnect handling')
finally:
    done=True;worker.join(2);print((session/'gamepad-bridge.json').read_text() if (session/'gamepad-bridge.json').exists() else 'No gamepad bridge receipt',flush=True);s.stop();os.environ.pop('LSB_TEST_AUTOCLOSE',None)
