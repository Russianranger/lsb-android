"""60 frames a second from a Direct3D 8 program to the pixels that Android reads.

A small Windows program with a model of the client's pacer runs under the frame
rate control on the real display path: DXVK, X server, capture. Each frame has a
colour of its own, so the reader knows which ones arrived. No game files.
"""
import json,mmap,os,re,socket,statistics,struct,sys,threading,time,uuid
from pathlib import Path
sys.path.insert(0,'/opt/lsb')
from frame_rate import FrameRate
from supervisor import Supervisor

SESSION,LOGS=Path('/session'),Path('/logs')
# Milliseconds and shares that a shared CI machine can be held to; the numbers are in the log.
LEAST_FPS,LEAST_TAKEN=float(os.environ.get('LSB_TEST_PACED_FPS','55')),.9


def reader(seen,stop):
    """What the Android display worker does, without the Surface."""
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(5);client.connect(str(SESSION/'native-display.sock'))
        with (SESSION/'framebuffer.bin').open('rb') as backing,mmap.mmap(backing.fileno(),0,access=mmap.ACCESS_READ) as pixels:
            while not stop.is_set():
                client.sendall(b'\x02');header=b''
                while len(header)<32:
                    part=client.recv(32-len(header));assert part,'The capture helper closed the connection';header+=part
                if struct.unpack('!8I',header)[7]&2:continue
                frame=(struct.unpack_from('<I',pixels,(360*1280+640)*4)[0]&0xffffff)-0x400000
                if 0<=frame<100000:seen.setdefault(frame,time.monotonic())


def main():
    (SESSION/'stop').unlink(missing_ok=True)
    s=Supervisor(dict(format=1,engine=os.environ.get('LSB_TEST_ENGINE','box64'),session_id=str(uuid.uuid4()),action='probe',audio=False,
        renderer=os.environ.get('LSB_TEST_RENDERER','software'),dxvk_version=os.environ.get('LSB_TEST_DXVK','2.5.3'),fex_x87=True,
        native_surface=True,shm_upload=True,dxvk_hud=False))
    s.req['frame_rate']='60'  # only a game launch may ask for it; here it sets up the display path
    os.environ['LSB_TEST_AUTOCLOSE']='1'
    seen,stop={},threading.Event()
    try:
        s.start()
        rate=FrameRate(s.req['session_id'],'60');shared=rate.prepare()['LSB_FRAME_RATE']
        worker=threading.Thread(target=reader,args=(seen,stop),daemon=True);worker.start()
        s.wait(s.spawn(s.wine_command(r'Z:\fixtures\frame-rate-check.exe',shared,'screen'),'paced-display.log'),120,'Paced frames')
        s.logs[-1].thread.join(3);stop.set();worker.join(6);rate.finish()
    finally:
        stop.set();s.stop();os.environ.pop('LSB_TEST_AUTOCLOSE',None)
    text=(LOGS/'paced-display.log').read_text(errors='replace');result=re.search(r'^LSB_RATE screen frames=(\d+) fps=([\d.]+) longest=([\d.]+) late=(\d+)',text,re.M)
    assert result,text[-3000:]
    total,fps=int(result[1]),float(result[2]);played=sorted(n for n in seen if n>=60)
    gaps=[(seen[b]-seen[a])*1000 for a,b in zip(played,played[1:])]
    report=dict(shown=total,fps=fps,longest_ms=float(result[3]),late=int(result[4]),taken=len(played),taken_percent=round(100*len(played)/max(1,total-60),1),
        taken_fps=round(len(gaps)*1000/max(1,sum(gaps)),2),gap_ms=dict(median=round(statistics.median(gaps),2),p95=round(sorted(gaps)[int(.95*len(gaps))],2)) if gaps else None,
        upload=s.state.get('shm_upload_active'),graphics=s.state.get('graphics'))
    print(json.dumps(report),flush=True);print(json.dumps({k:v for k,v in json.loads((LOGS/'frame-rate.json').read_text()).items() if k!='timeline'}),flush=True)
    assert fps>LEAST_FPS and report['taken_percent']>100*LEAST_TAKEN and report['taken_fps']>LEAST_FPS*LEAST_TAKEN,report
    print('PASS: 60 paced Direct3D 8 frames a second reach the shared pixels',flush=True)


if __name__=='__main__':main()
