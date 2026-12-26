"""The frame rate control inside a translated program: every register is kept, a model
of the client's pacer runs at an even 60 with its world at real speed, and waits for a
worker thread are short. A step of a live session, or a session of its own.

PRoot without its syscall filter handles every system call itself. LSB_TEST_PACING=loose
asks for the same behavior there and leaves more room in the numbers."""
import contextlib,json,os,re,signal,sys,uuid
from pathlib import Path
sys.path.insert(0,'/opt/lsb')
from frame_rate import FrameRate,analyse,snapshot


class Ready(Exception):pass


@contextlib.contextmanager
def session(frame_rate=None,**request):
    """A live session: X server, Windows prefix, graphics and capture, up to the point where
    the launcher's own check opens its window. That one has no time limit, because on the
    device a person closes it. Here, nothing may wait for longer than five minutes."""
    from supervisor import Supervisor
    Path('/session/stop').unlink(missing_ok=True)
    s=Supervisor(dict(request,format=1,engine=os.environ.get('LSB_TEST_ENGINE','box64'),session_id=str(uuid.uuid4()),audio=False,action='probe',fex_x87=True))
    if frame_rate:s.req['frame_rate']=frame_rate  # only a game launch may ask for it; here it sets up the display path
    spawn=s.spawn
    def until_the_check(args,*rest,**options):
        if any('runtime-probe.exe' in str(part) for part in args):raise Ready()
        return spawn(args,*rest,**options)
    def late(*unused):raise TimeoutError('No end after five minutes, in phase '+str(s.state.get('phase')))
    signal.signal(signal.SIGALRM,late);signal.alarm(300)
    s.spawn,s.check_graphics_pixels=until_the_check,lambda:None
    try:
        try:s.start()
        except Ready:pass
        s.spawn=spawn;yield s
    finally:signal.alarm(0);s.stop()


def check(s):
    loose=os.environ.get('LSB_TEST_PACING')=='loose'
    for case in ('state','60','waits'):
        rate=FrameRate(s.req['session_id'],'60');shared=rate.prepare()['LSB_FRAME_RATE']
        s.wait(s.spawn(s.wine_command(r'Z:\fixtures\frame-rate-check.exe',shared,case),'frame-rate-check.log'),150,'Frame rate checks');s.logs[-1].thread.join(3)
        text='\n'.join(re.findall(r'^LSB_RATE .*$',Path('/logs/frame-rate-check.log').read_text(errors='replace'),re.M));print(text,flush=True)
        report=analyse(snapshot(rate.path));rate.finish()
        if case=='state':assert re.search(r'^LSB_RATE state errors=0 divisor=0 ',text,re.M),'The call changed the state of the program'
        elif case=='60':
            print(json.dumps({k:v for k,v in report.items() if k!='timeline'}),flush=True)
            seen=[(float(a),float(b)) for a,b in re.findall(r' fps=([\d.]+) world=([\d.]+)',text)]
            assert report['state']=='pacing' and not report['failures'] and len(seen)==5,report
            assert seen[0][0]>(50 if loose else 57) and all(abs(world-1)<(.04 if loose else .02) for _,world in seen),seen
        else:
            waited={int(a):int(b) for a,b in re.findall(r'worker_us=(\d+) waited_us=(\d+)',text)}
            assert waited[50]<(3000 if loose else 900) and 30000<=waited[30000]<(45000 if loose else 34000),waited
    print('PASS: frame rate control keeps every register, an even 60, the speed of the world and short waits'+(' (compatibility mode)' if loose else ''),flush=True)


if __name__=='__main__':
    with session(renderer='software') as live:check(live)
