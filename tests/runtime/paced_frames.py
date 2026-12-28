"""The frame rate control inside a translated program: every register is kept, a model
of the client's pacer runs at an even 60 with its world at real speed, and waits for a
worker thread are short. What the client keeps asking Windows for no longer costs a trip to
another process each time, and it learns which characters are hidden without a wait. Its
main thread stays on the core that it was given. A step of a live session, or a session of
its own.

PRoot without its syscall filter handles every system call itself. LSB_TEST_PACING=loose
asks for the same behavior there and leaves more room in the numbers."""
import contextlib,json,os,re,signal,sys,time,uuid
from pathlib import Path
sys.path.insert(0,'/opt/lsb')
import frame_profile,game_cores,visible_characters
from frame_rate import FrameRate,analyse,chores,snapshot,visibility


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
    check_chores(s)
    check_visibility(s)


def visibility_case(s,case,program='visibility-check.exe',limit=150,cores=None):
    """One case of the visibility test: what the program says, its two reports, and nothing left behind."""
    rate=FrameRate(s.req['session_id'],'60');shared=rate.prepare()['LSB_FRAME_RATE'];frames=Path(str(rate.path)+'.frames')
    frames.write_bytes(bytes(frame_profile.SIZE))
    process=s.spawn(s.wine_command('Z:\\fixtures\\'+program,shared,case),'visibility-check.log')
    if cores is not None: # as client_launch.py does while the game runs
        cores.started(program)
        while process.poll() is None:cores.poll();time.sleep(.3)
    s.wait(process,limit,'Visibility checks');s.logs[-1].thread.join(3)
    text='\n'.join(re.findall(r'^LSB_SIGHT .*$',Path('/logs/visibility-check.log').read_text(errors='replace'),re.M));print(text,flush=True)
    data,recorded=snapshot(rate.path),frame_profile.snapshot(frames);rate.finish();frames.unlink()
    return text,data,recorded


def expect(condition,message):
    assert condition,message
    print('PASS:',message,flush=True)


def check_visibility(s):
    """With the graphics chip of tests/windows/visibility-d3d.c. paced_display.py has a real Direct3D 8."""
    for case in visible_characters.CASES:
        text,data,_=visibility_case(s,case);visible_characters.judge(case,text,visibility(data),expect)
    cores=main_core(s);text,data,recorded=visibility_case(s,'compare',cores=cores)
    visible_characters.judge_comparison(text,analyse(data)['compared'],frame_profile.analyse(recorded),expect)
    cores.finish();report=json.loads(Path('/logs/game-cores.json').read_text());print(json.dumps(report),flush=True)
    # Two of the five changes are part of the comparison: away from the core for six seconds, and back.
    expect(report['state']=='placed' and report['placed']==5 and not report['refused'] and not report['undone_by_system'] and 65<report['on_fast_core_percent']<90,
           'the main thread keeps the fastest core, and gives it back for the comparison')
    expect('Xtigervnc' in cores.others and not cores.strays,'everything else of the session stays off it: '+', '.join(sorted(cores.others)))


def main_core(s):
    """The cores of this machine, one of them made up to be faster than the others. The kernel
    does the rest for real."""
    cores=sorted(game_cores.allowed());folder=Path('/session/cpu')
    for core in cores:
        one=folder/('cpu%d'%core);one.mkdir(parents=True,exist_ok=True);(one/'cpu_capacity').write_text('1024' if core==cores[-1] else '400')
    class Cores(game_cores.GameCores):
        """Looks after each round where everything else may run now."""
        others,strays=set(),[]
        def everything_else(self):
            super().everything_else()
            for process in map(int,filter(str.isdigit,os.listdir('/proc'))):
                try:name=Path('/proc/%d/comm'%process).read_text().strip()
                except OSError:continue
                if process!=self.pid and name not in game_cores.AROUND:continue
                may=[game_cores.allowed(t) for t in self.threads(process) if t!=self.pid]
                self.others|={name} if may else set();self.strays+=[(name,m) for m in may if m not in (None,self.rest)]
    if len(cores)<4:game_cores.fastest=lambda speed:max(speed) # a small machine for tests; a phone has eight
    return Cores(s.req['session_id'],cpu=folder)


def check_chores(s):
    """The real functions under this Wine, as often as the client calls them, alone and with the DLL's help."""
    for case in ('locks','client'):
        rate=FrameRate(s.req['session_id'],'30');shared=rate.prepare()['LSB_FRAME_RATE']
        s.wait(s.spawn(s.wine_command(r'Z:\fixtures\game-chores-check.exe',shared,case),'game-chores-check.log'),200,'Checks of the regular calls');s.logs[-1].thread.join(3)
        text='\n'.join(re.findall(r'^LSB_CHORES .*$',Path('/logs/game-chores-check.log').read_text(errors='replace'),re.M));print(text,flush=True)
        report=chores(snapshot(rate.path));rate.finish()
    print('LSB_CHORES report '+json.dumps(report),flush=True)
    alone,helped=(dict((k,float(v)) for k,v in re.findall(r'(\w+_ms)=([\d.]+)',line)) for line in re.findall(r' client (.*)$',text,re.M))
    # Each part found its place in this Wine, and none of them asks as before.
    assert all(part['active'] for part in report.values()),report
    assert report['network']['from_memory']>=40 and report['network']['refreshed']>=4 and helped['longest_ms']<max(1.5,alone['network_ms']/2),(alone,helped)
    assert report['window']['from_memory']>200 and report['input']['left_out']>800 and report['locks']['without_kernel']>3000,report
    frame=lambda row:row['input_ms']+row['window_ms']+row['locks_ms']
    assert frame(helped)<frame(alone)/3,(alone,helped)
    print('PASS: a network look takes %.2f instead of %.2f ms, and the regular calls of a frame %.3f instead of %.3f ms'%(helped['network_ms'],alone['network_ms'],frame(helped),frame(alone)),flush=True)


if __name__=='__main__':
    with session(renderer='software') as live:check(live)
