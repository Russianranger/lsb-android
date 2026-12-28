import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runtime'))
import client_launch
import frame_profile as fp
from startup_image import PROFILE, TRACE, instrument
from supervisor import validate_request
from test_startup_image import fixture

ROOT=Path(__file__).resolve().parents[2]
RATE=1000000  # ticks per second, so one tick is one microsecond
MAIN,CORE=1<<28,3<<28


class Report:
    """Packs a report byte by byte, independently of the game side."""
    def __init__(self,normal=1000,stall=30,long=2,rate=RATE):
        self.head=dict.fromkeys(fp.FIELDS,0)
        self.head.update(magic=0x31505346,version=2,size=fp.SIZE,sequence=8,state=15,tsc_start=1000,qpc_start=500*10**7,
            tsc_now=1000+100*RATE,qpc_now=600*10**7,qpc_frequency=10**7,ticks_per_second=rate,calls=5,stall_ms=48,long_ms=250,
            normal_frames=normal,stall_frames=stall,long_frames=long,frames=normal+stall+long,stalls=stall+long)
        self.slots,self.sites,self.stalls,self.times,self.others,self.aparts=[],[],[],[],[],[]
    def average(self,kind,**ms):
        for key,value in ms.items():self.head[kind+'_'+key]=int(value*1000*self.head[kind+'_frames'])
    def slot(self,dll,name,ordinal=0,muted=0,path=0,kind=0):
        self.slots.append((1,kind,muted,path,ordinal,dll,name));return len(self.slots)-1
    def site(self,slot,where,usual=0,stalled=0,stalls=0,slow=0,interval=0,level=0,total=None,shape=(0,0,0,0,b''),own=0,own_stalled=0):
        total=int(usual*1000*self.head['normal_frames']+stalled*1000*self.head['stall_frames']) if total is None else total
        self.sites.append((slot,where,10,slow,total,60000,int(usual*1000*self.head['normal_frames']),int(stalled*1000*self.head['stall_frames']),
            0,int(interval*1000*max(0,slow-1)),int(own*1000*self.head['normal_frames']),int(own_stalled*1000*self.head['stall_frames']),
            max(0,slow-1),stalls,shape[0],shape[1],shape[2],shape[3],shape[4],level))
    def stall(self,frame,start_ms,ms,calls=(),gaps=()):
        self.stalls.append((frame,7,1000+int(start_ms*1000),int(ms*1000),int(sum(c[3] for c in calls)*1000),0,0,calls,gaps))
    def bytes(self):
        data=bytearray(fp.SIZE);self.head['slots']=len(self.slots);self.head['sites']=len(self.sites)
        fp.HEADER.pack_into(data,0,*(self.head[k] for k in fp.FIELDS))
        for i,(whole,work) in enumerate(self.times):struct.pack_into('<HH',data,1304+4*i,whole,work)
        for i,row in enumerate(self.slots):struct.pack_into('<4BI20s44s',data,66840+72*i,*row)
        for i,row in enumerate(self.sites):struct.pack_into('<4I8Q3IH2B4sI',data,140568+104*(i*7%2048),*row)
        for i,row in enumerate(self.stalls):
            at=353560+264*i;struct.pack_into('<2IQ4I',data,at,*row[:7])
            for n,(slot,where,depth,ms,*begin) in enumerate(row[7]):struct.pack_into('<8I',data,at+32+32*n,slot,where,depth,int(ms*1000),int(ms*1000),int(1000*sum(begin)),1,60)
            for n,(a,b,c,d,ms,*begin) in enumerate(row[8]):struct.pack_into('<6I',data,at+192+24*n,a,b,c,d,int(ms*1000),int(1000*sum(begin)))
        self.head['others']=max(self.head['others'],len(self.others));struct.pack_into('<I',data,268,self.head['others'])
        for i,(slot,where,thread,start_ms,ms) in enumerate(self.others):
            struct.pack_into('<4IQIH2B4sI',data,488728+40*i,slot,where,thread,int(ms*1000),1000+int(start_ms*1000),0xabc,20,ord('d'),2,b'dat',0)
        for i,(start_ms,end_ms) in enumerate(self.aparts):struct.pack_into('<2Q',data,529688+16*i,1000+int(start_ms*1000),1000+int(end_ms*1000))
        return bytes(data)


def slow_call():
    """30 stalls of 72 ms, once a second: a 50 ms call uses up 12 ms of sleep first."""
    r=Report();r.average('normal',whole=33.4,call=24,sleep=12,present=1);r.average('stall',whole=71.4,call=62,sleep=0,present=1)
    r.average('long',whole=2000,call=1990)
    wait=r.slot(b'KERNEL32.dll',b'Sleep',kind=1,path=255);disk=r.slot(b'KERNEL32.dll',b'GetFileAttributesA',path=1)
    load=r.slot(b'KERNEL32.dll',b'ReadFile');draw=r.slot(b'd3d8.device',b'DrawIndexedPrimitive')
    r.site(wait,MAIN|0x100,usual=12);r.site(draw,MAIN|0x300,usual=3,stalled=3)
    r.site(disk,MAIN|0x200,usual=.1,stalled=50.1,stalls=30,slow=30,interval=1017,shape=(0xabcdef,31,ord('d'),3,b'dat'))
    r.site(load,MAIN|0x400,usual=0,stalled=0,total=4000000)          # loading only
    for n in range(30):r.stall(35*n,1000+1017*n,71.4,[(disk,MAIN|0x200,0,50.1)])
    r.stall(1100,40000,2500,[(load,MAIN|0x400,0,2000)]);r.stall(1101,43000,1500,[(load,MAIN|0x400,0,1400)])
    r.times=[(3340,2140)]*1000+[(7140,7040)]*30+[(65535,65535)]*2
    return r


class LayoutContracts(unittest.TestCase):
    def test_both_sides_agree_on_every_size_and_offset(self):
        source=(ROOT/'windows/frame-profile.c').read_text()
        def stated(expression):
            return int(re.search(re.escape(expression)+r'==(\d+)',source).group(1))
        self.assertEqual(stated('sizeof(Report)'),fp.SIZE)
        for name,value in dict(tsc_start=32,of=88,slots=232,frame_ms=fp.HEADER.size,frame_times=fp.TIMES_AT,slot=fp.SLOTS_AT,site=fp.SITES_AT,stall=fp.STALLS_AT,other=fp.OTHERS_AT,apart=fp.APARTS_AT).items():
            self.assertEqual(stated('offsetof(Report,'+name+')'),value,name)
        for name,value in dict(Call=fp.CALL.size,Gap=fp.GAP.size,Stall=fp.STALL_SIZE,Site=fp.SITE.size,Slot=fp.SLOT.size,OtherCall=fp.OTHER.size).items():
            self.assertEqual(stated('sizeof('+name+')'),value,name)
        for name,value in dict(FP_SLOTS=fp.SLOTS,FP_SITES=fp.SITES,FP_STALLS=fp.STALLS,FP_FRAMES=fp.FRAMES,FP_CALLS=fp.CALLS,FP_GAPS=fp.GAPS,FP_OTHERS=fp.OTHERS,FP_HISTOGRAM=fp.HISTOGRAM,FP_APART=fp.APARTS,FP_VERSION=fp.VERSION).items():
            self.assertEqual(int(re.search(r'#define '+name+r' (\d+)u',source).group(1)),value,name)
        self.assertIn('#define FP_MAGIC 0x%xu'%fp.MAGIC,source)


class Findings(unittest.TestCase):
    def test_a_slow_call_is_named_and_loading_does_not_hide_it(self):
        r=fp.analyse(slow_call().bytes())
        self.assertEqual(r['finding'],dict(cause='call',call='kernel32.dll!GetFileAttributesA',caller='FFXiMain+0x200',explains_percent=100.0,waits=False))
        top=r['suspects'][0];self.assertEqual((top['slow_every_ms'],top['slow_in_stalls']),(1017.0,30))
        self.assertEqual(top['argument'],dict(hash='00abcdef',length=31,folders=3,drive='d',extension='dat'))
        # The lost sleep counts as added time: 38 ms longer, but 50 ms of extra work.
        self.assertAlmostEqual(r['stalls']['added_ms'],50,delta=.1);self.assertAlmostEqual(r['stalls']['every_ms'],1017,delta=1)
        self.assertNotIn('kernel32.dll!ReadFile',[s['call'] for s in r['suspects']])
        self.assertEqual((r['stalled_frames'],r['loading_frames']),(30,2))
        self.assertAlmostEqual(r['fps']['average'],1030/(33.4+71.4*.03),delta=.1);self.assertAlmostEqual(r['fps']['without_stalls'],29.94,delta=.01)
        self.assertEqual(r['work_ms'],dict(median=21.4,p95=21.4,within_16_7_ms_percent=0.0))
        self.assertLess(len(json.dumps(r)),100000)

    def test_the_innermost_call_is_preferred_over_the_one_around_it(self):
        r=slow_call();outer=r.slot(b'USER32.dll',b'DispatchMessageA')
        r.site(outer,MAIN|0x500,usual=.1,stalled=50.4,stalls=30,slow=30,interval=1017)
        row=list(r.sites[2]);row[-1]=1;r.sites[2]=tuple(row)
        self.assertEqual(fp.analyse(r.bytes())['finding']['call'],'kernel32.dll!GetFileAttributesA')

    def test_time_between_two_calls_is_the_games_own_code(self):
        r=Report(stall=20,long=0);r.average('normal',whole=33.4,call=30,sleep=20);r.average('stall',whole=70,call=10,sleep=0)
        a=r.slot(b'd3d8.device',b'EndScene');b=r.slot(b'dinput8.device',b'Poll');r.site(a,MAIN|1,usual=.1,stalled=.1);r.site(b,CORE|2,usual=.1,stalled=.1)
        for n in range(20):r.stall(n,1000*n,70,gaps=[(a,MAIN|1,b,CORE|2,55),(b,CORE|2,a,MAIN|1,2)])
        r.times=[(3340,1340)]*1020;found=fp.analyse(r.bytes())
        self.assertEqual(found['finding']['cause'],'game_code')
        self.assertEqual((found['finding']['after'],found['finding']['before']),('d3d8.device!EndScene FFXiMain+0x1','dinput8.device!Poll polcore+0x2'))
        self.assertEqual(found['own_code'][0]['stalls'],20)

    def test_the_games_own_code_is_listed_by_place(self):
        r=slow_call();lock=r.slot(b'd3d8.vertices',b'Lock');first=fp.analyse(r.bytes())
        self.assertEqual(first['busiest_code'],[]);self.assertNotIn('frames_left_out_to_compare',first)
        r.site(lock,MAIN|0x2dd38,usual=.1,own=4.5,own_stalled=9);r.site(lock,MAIN|0x600,usual=.1,own=.01,own_stalled=12);r.site(lock,MAIN|0x700,own=.01)
        found=fp.analyse(r.bytes())['busiest_code']
        self.assertEqual(found,[dict(after='d3d8.vertices!Lock FFXiMain+0x600',times=10,ms_per_frame=.01,ms_per_stall=12.0),
                                dict(after='d3d8.vertices!Lock FFXiMain+0x2dd38',times=10,ms_per_frame=4.5,ms_per_stall=9.0)])

    def test_the_seconds_of_a_comparison_are_told_and_left_out(self):
        r=slow_call();r.head.update(compared=700,aparts=2);r.aparts=[(20000,26000),(35000,41000)]
        d=fp.Decoder(r.bytes());self.assertEqual([(round(a,3),round(b,3)) for a,b in d.aparts()],[(520.0,526.0),(535.0,541.0)])
        seen=[]
        class Sampler:
            def explain(self,windows,loading):seen.append((windows,loading));return {}
            def during(self,spans):return None
        found=fp.analyse(r.bytes(),Sampler());self.assertEqual(found['frames_left_out_to_compare'],700)
        self.assertEqual((len(seen[0][0]),len(seen[0][1]),seen[0][1][2:]),(30,4,d.aparts()))  # loading, and both stretches

    def waiting(self):
        """Ten stalls of 92 ms, in which the main thread only sleeps."""
        r=Report(stall=10,long=0);r.average('normal',whole=33.4,call=30,sleep=20);r.average('stall',whole=92,call=90,sleep=80)
        r.wait=r.slot(b'KERNEL32.dll',b'Sleep',kind=1);r.site(r.wait,MAIN|9,stalled=80,stalls=10);r.times=[(3340,1340)]*1010
        for n in range(10):r.stall(n,1000*n,92,[(r.wait,MAIN|9,0,80)])
        return r

    def test_the_call_that_a_worker_is_stuck_in_is_named(self):
        r=self.waiting();read=r.slot(b'KERNEL32.dll',b'CreateFileA',path=1);net=r.slot(b'WS2_32.dll',b'',ordinal=18);log=r.slot(b'KERNEL32.dll',b'WriteFile')
        for n in range(10):
            r.others.append((read,MAIN|0x77,40+n%2,1000*n+5,70));r.others.append((net,CORE|1,50,1000*n,92))   # a wait for the network says nothing
        for n in range(20):r.others.append((log,MAIN|0x88,60,500*n+300,20))                                 # as often outside the stalls
        found=fp.analyse(r.bytes());self.assertEqual(found['finding']['worker_call'],'kernel32.dll!CreateFileA')
        self.assertEqual(len(found['other_threads']),1);row=found['other_threads'][0]
        self.assertEqual((row['caller'],row['threads'],row['calls'],row['average_ms'],row['in_stalls_percent'],row['otherwise_percent']),('FFXiMain+0x77',2,10,70.0,76.09,0.0))
        self.assertEqual(row['argument'],dict(hash='00000abc',length=20,folders=2,drive='d',extension='dat'))
        # After more calls than the ring holds, only the time that it still covers is compared.
        r.others=[(read,MAIN|0x77,40,1000*n+5,70) for n in range(5,10)];r.head['others']=5000
        self.assertAlmostEqual(fp.analyse(r.bytes())['other_threads'][0]['in_stalls_percent'],100*5*70/(4*92),delta=20)

    def test_a_sleep_that_runs_over_is_named_too(self):
        r=Report(long=0);r.average('normal',whole=33.4,call=30,sleep=20);r.average('stall',whole=70,call=66.6,sleep=56.6)
        s=r.slot(b'KERNEL32.dll',b'Sleep',kind=1);r.site(s,MAIN|9,usual=20,stalled=56.6,stalls=30,slow=30);r.times=[(3340,1340)]*1030
        for n in range(30):r.stall(n,1000*n,70,[(s,MAIN|9,0,56.6)])
        self.assertEqual(fp.analyse(r.bytes())['finding']['call'],'kernel32.dll!Sleep')

    def test_no_frames_no_stalls_and_no_single_cause(self):
        self.assertEqual(fp.analyse(Report(0,0,0).bytes())['finding']['cause'],'no_frames')
        r=Report(stall=0,long=0);r.average('normal',whole=33.4,call=30,sleep=20);r.times=[(3340,1340)]*1000
        self.assertEqual(fp.analyse(r.bytes())['finding']['cause'],'no_stalls')
        self.assertNotIn('stall_ms_at_60',fp.analyse(r.bytes()));r.head['stall_ms']|=28<<16;fast=fp.analyse(r.bytes())
        self.assertEqual((fast['stall_ms'],fast['stall_ms_at_60'],fast['work_ms']['median']),([48,250],28,13.4));self.assertIn('28 ms at 60 FPS',fast['finding']['note'])
        r=Report(long=0);r.average('normal',whole=33.4,call=30);r.average('stall',whole=73.4,call=54);r.times=[(3340,1340)]*1030
        for n in range(6):r.site(r.slot(b'KERNEL32.dll',b'Call%d'%n),MAIN|n,usual=0,stalled=4,stalls=5)
        for n in range(30):r.stall(n,1000*n,73.4)
        self.assertEqual(fp.analyse(r.bytes())['finding']['cause'],'mixed')

    def test_damaged_or_hostile_fields_never_reach_the_report(self):
        r=slow_call()
        for name in (b'D:\\secret\\file',b'password=hunter2',b'\xff\xfe\x01',b'a"b'):
            r.site(r.slot(b'evil dll.dll',name,ordinal=5),2<<28|7,usual=1)
        r.site(r.slot(b'WS2_32.dll',b'',ordinal=16),0,usual=1);r.site(0,MAIN|8,usual=1,total=10**15);r.site(900,MAIN|8,usual=1)
        text=json.dumps(fp.analyse(r.bytes()))
        for private in ('secret','hunter2','evil','\\u'):self.assertNotIn(private,text)
        self.assertIn('unknown!ordinal_5',text);self.assertIn('ws2_32.dll!recv',text);self.assertNotIn('1000000000',text)

    def test_only_finished_copies_are_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'p';good=slow_call()
            path.write_bytes(good.bytes());self.assertEqual(len(fp.snapshot(path)),fp.SIZE)
            path.write_bytes(bytes(fp.SIZE));self.assertIsNone(fp.snapshot(path))
            path.write_bytes(good.bytes()[:-1]);self.assertIsNone(fp.snapshot(path))
            good.head['sequence']=9;path.write_bytes(good.bytes())
            with mock.patch('time.sleep'):self.assertIsNone(fp.snapshot(path))
        for key,value in (('magic',1),('version',1),('size',5)):
            wrong=slow_call();wrong.head[key]=value
            with self.assertRaises(ValueError):fp.analyse(wrong.bytes())


class KernelSamples(unittest.TestCase):
    def sampler(self):
        s=fp.Sampler('game.exe')
        # Ten milliseconds apart for ten seconds; the first 100 ms of each second is a stall.
        run=wait=0
        for i in range(1000):
            stalled=i%100<10;run+=1000000 if stalled else 4000000;wait+=8000000 if stalled else 0
            s.at.append(50+i/100);s.run_ns.append(run);s.wait_ns.append(wait);s.state.append(ord('t' if stalled else 'S'));s.cpu.append(7 if stalled else 3)
            s.call.append(-1 if stalled else 98);s.wait_name.append(0);s.server_run.append(0);s.server_cpu.append(7)
        s.server_seen=True;return s
    def test_stalls_are_compared_with_the_rest(self):
        s=self.sampler();r=s.explain([(50+n-.001,50+n+.095) for n in range(10)],[(59.5,59.9)])
        self.assertGreater(r['during_stalls']['waiting_for_cpu_percent'],70);self.assertLess(r['other_frames']['waiting_for_cpu_percent'],5)
        self.assertGreater(r['during_stalls']['stopped_by_proot_percent'],85);self.assertGreater(r['during_stalls']['same_cpu_as_server_percent'],85)
        self.assertEqual(r['other_frames']['stopped_by_proot_percent'],0.0);self.assertEqual(list(r['other_frames']['cpus']),['3'])
        self.assertLess(r['during_stalls']['samples']+r['other_frames']['samples'],970)  # loading is in neither
        # What PRoot had stopped the game for: signals here, and one system call.
        s.call[5]=56;stops=s.explain([(50+n-.001,50+n+.095) for n in range(10)]);named=stops['during_stalls']['stopped_in']
        self.assertEqual((named[s.label(56)],set(named),stops['other_frames']['stopped_in']),(1,{'signal',s.label(56)},{}));self.assertGreater(named['signal'],80)
    def test_a_wait_names_the_thread_that_was_working(self):
        r=Findings.waiting(self)
        # Both sides on one clock: the first stall starts at 50 s, then one every second.
        r.head.update(qpc_start=50*10**7,qpc_now=150*10**7)
        s=self.sampler();s.crowd=crowd=fp.Crowd(1);hertz=os.sysconf('SC_CLK_TCK')
        def member(name,first,busy):
            m=dict(fd=-1,name=name,first=first,time=fp.array('L'),state=fp.array('B'));used=0.0
            for j in range(first,250):
                on=busy(j);used+=hertz*.04 if on else 0;m['time'].append(int(used));m['state'].append(ord('R' if on else 'S'))
            crowd.members.append(m)
        for j in range(250):crowd.at.append(50+j*.04)
        member('game main thread',0,lambda j:False);member('game thread 3',0,lambda j:j%25 in (1,2))
        member('wineserver',50,lambda j:True);member('dxvk-cs',240,lambda j:True)  # always busy; too new to say
        report=fp.analyse(r.bytes(),s);self.assertEqual(report['finding']['busy_meanwhile'],['game thread 3'])
        rows={m['name']:m for m in report['kernel']['busier_during_stalls']};self.assertEqual(report['kernel']['busier_during_stalls'][0]['name'],'game thread 3')
        self.assertGreater(rows['game thread 3']['during_stalls']['cpu_percent'],60);self.assertLess(rows['game thread 3']['other_frames']['cpu_percent'],5)
        self.assertEqual(rows['game thread 3']['states'],dict(R=20,D=0,t=0));self.assertEqual(list(rows),['game thread 3'])
    @unittest.skipUnless(Path('/proc/self/task').exists(),'needs Linux')
    def test_the_crowd_follows_threads_that_come_and_go(self):
        import threading
        def start():
            stop=threading.Event();worker=threading.Thread(target=stop.wait);worker.start();return worker,stop
        def end(pair):
            pair[1].set();pair[0].join()
            while Path('/proc/self/task/%d'%pair[0].native_id).exists():time.sleep(.001)
        crowd=fp.Crowd(os.getpid());self.addCleanup(crowd.close);opened=[];real=os.open
        early=start();late=None
        try:
            with mock.patch('os.open',lambda path,*a,**k:(opened.append(str(path)),real(path,*a,**k))[1]):
                crowd.sample(0.0);before=[m['name'] for m in crowd.members]
                self.assertIn('game main thread',before);self.assertTrue(any(n.startswith('game thread') for n in before))
                # A worker that starts right after a look is found one second later, not five.
                late=start()
                for n in range(1,fp.Crowd.THREADS+2):crowd.sample(n*.04)
                self.assertEqual(len(crowd.members),len(before)+1);self.assertEqual(crowd.members[-1]['first'],fp.Crowd.THREADS)
                self.assertEqual(len(crowd.members[-1]['time']),2)
                # One that ended keeps what was seen of it, and is not read again.
                gone=next(m for m in crowd.live if os.readlink('/proc/self/fd/%d'%m['fd']).endswith('/%d/stat'%early[0].native_id))
                end(early);early=None;live,seen=len(crowd.live),len(gone['time']);crowd.sample(2.0);crowd.sample(2.04)
                self.assertEqual(len(crowd.live),live-1);self.assertIsNone(gone['fd']);self.assertEqual(len(gone['time']),seen)
            self.assertFalse([p for p in opened if 'cmdline' in p]);self.assertEqual({p.rsplit('/',1)[1] for p in opened},{'stat'})
        finally:
            for pair in (early,late):
                if pair:end(pair)
    def test_processes_around_the_game_are_known_by_their_short_names(self):
        names={'10':'libproot.so','11':'libproot.so','12':'x11-frame-bridg','13':'ssianranger.lsb','14':'wineserver','15':'some-other-app','16':'xi_map'}
        folders=lambda path:list(names)+['self','7'] if path=='/proc' else []
        crowd=fp.Crowd(7)
        with mock.patch('os.listdir',folders),mock.patch.object(fp.Crowd,'comm',staticmethod(lambda folder:names[folder.rsplit('/',1)[1]])),\
             mock.patch('builtins.open',mock.mock_open(read_data='Name:\tx\nTracerPid:\t11\n')),mock.patch('os.open',return_value=-1):crowd.find_processes()
        self.assertEqual([m['name'] for m in crowd.members],['proot, other','proot of the game','x11-frame-bridge','launcher app','wineserver','xi_map'])
        self.assertIn(('p',15),crowd.known)
    def test_a_thread_that_names_itself_late_gets_that_name(self):
        crowd=fp.Crowd(1);member=dict(fd=None,name='game thread 1');named=dict(fd=None,name='game thread 2');crowd.fresh=[(member,'/a'),(named,'/b')]
        with mock.patch.object(fp.Crowd,'comm',staticmethod(lambda folder:{'/a':'dxvk-cs','/b':'my name is D:\\x'}.get(folder,'game.exe'))),mock.patch('os.listdir',return_value=[]):crowd.find_threads()
        self.assertEqual((member['name'],named['name'],crowd.fresh),('dxvk-cs','game thread 2',[]))
    def test_a_stretch_without_calls_was_either_work_or_a_wait(self):
        # One stall a second, 80 ms long. From 10 to 60 ms into it, no measured call begins.
        def report(state,call,wait=''):
            r=Report(stall=30,long=0);r.average('normal',whole=33.4,call=30,sleep=20);r.average('stall',whole=80,call=10,sleep=0)
            a=r.slot(b'KERNEL32.dll',b'HeapAlloc');b=r.slot(b'KERNEL32.dll',b'HeapFree');r.site(a,CORE|1,usual=.1,stalled=.1);r.site(b,CORE|2,usual=.1,stalled=.1)
            for n in range(30):r.stall(30*n,1000+1000*n,80,[(a,CORE|1,0,2,9.5)],[(a,CORE|1,b,CORE|2,50,10),(b,CORE|2,a,CORE|1,8,62)])
            r.head.update(qpc_start=50*10**7,qpc_now=150*10**7);s=fp.Sampler('game.exe');s.names.append(wait)
            for i in range(4000):
                t=(i*10-1000)%1000;inside=i>=100 and 10<=t<60
                s.at.append(50+i/100+.0001);s.run_ns.append(0);s.wait_ns.append(0);s.cpu.append(1);s.server_run.append(0);s.server_cpu.append(1)
                s.state.append(ord(state if inside else 'S'));s.call.append(call if inside else 72);s.wait_name.append(1 if inside and wait else 0)
            return fp.analyse(r.bytes(),s)
        with mock.patch('platform.machine',return_value='aarch64'):
            work,waiting=report('R',-1),report('S',63,'pipe_read')
        self.assertEqual(work['finding']['cause'],'game_code');self.assertEqual(work['own_code'][0]['thread']['running_percent'],100.0)
        self.assertEqual((waiting['finding']['cause'],waiting['finding']['after']),('unmeasured_wait','kernel32.dll!HeapAlloc polcore+0x1'))
        top=waiting['own_code'][0];self.assertEqual((top['stalls'],top['average_ms'],top['every_ms']),(30,50.0,1000.0))
        self.assertEqual(top['thread'],dict(samples=150,running_percent=0.0,stopped_by_proot_percent=0.0,system_calls=dict(read=150),kernel_waits=dict(pipe_read=150)))
        self.assertEqual((waiting['own_code'][1]['average_ms'],waiting['own_code'][1]['stalls']),(8.0,30))  # not only the longest of each stall
        self.assertEqual(waiting['recent_stalls'][0]['top'][0]['at_ms'],9.5)
    def test_too_few_samples_give_a_reason(self):
        s=fp.Sampler('game.exe');s.error='PermissionError'
        self.assertEqual(s.explain([]),dict(available=False,samples=0,reason='PermissionError'))
    @unittest.skipUnless(Path('/proc/self/schedstat').exists() and os.path.exists('/proc/thread-self/stat'),'needs Linux scheduler statistics')
    def test_real_thread_reads(self):
        thread=fp.Thread(os.getpid());first=thread.times();end=time.monotonic()+.05
        while time.monotonic()<end:pass
        self.assertGreater(thread.times()[0],first[0]);self.assertEqual(thread.place()[0],'R');thread.close()
        name=Path('/proc/self/comm').read_text().strip();self.assertIsNotNone(fp.find_process(name));self.assertIsNone(fp.find_process('no-such-game'))


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name);self.profile=fp.FrameProfile('0'*36,self.path,self.path)
    def report(self):
        r=json.loads((self.path/'frame-profile.json').read_text());self.assertEqual((r['format'],r['session_id'],r['policy']),(1,'0'*36,'fixed_metadata_only'))
        return r
    def test_a_launch_leaves_one_report_and_no_shared_file(self):
        self.assertEqual(self.report()['finding']['cause'],'not_started')
        env=self.profile.prepare();shared=self.path/'frame-profile.bin'
        self.assertEqual(env,{'LSB_FRAME_PROFILE':'Z:'+str(shared).replace('/','\\')});self.assertEqual(shared.stat().st_size,fp.SIZE)
        self.assertEqual(self.report()['finding']['cause'],'waiting')
        # Reports are refreshed during play, but not on every pass of the launch loop.
        shared.write_bytes(slow_call().bytes());self.profile.poll();self.assertEqual(self.report()['finding']['cause'],'call')
        shared.write_bytes(bytes(fp.SIZE));self.profile.poll();self.assertEqual(self.report()['finding']['cause'],'call')
        shared.write_bytes(slow_call().bytes());self.profile.finish();self.assertEqual(self.report()['finding']['call'],'kernel32.dll!GetFileAttributesA')
        self.assertFalse(shared.exists());before=(self.path/'frame-profile.json').read_bytes()
        self.profile.finish();self.assertEqual((self.path/'frame-profile.json').read_bytes(),before)
    def test_every_failure_becomes_a_reason(self):
        new=lambda:fp.FrameProfile('0'*36,self.path,self.path);shared=self.path/'frame-profile.bin'
        self.profile.prepare();self.profile.finish();self.assertEqual(self.report()['finding']['cause'],'not_loaded')
        damaged=new();damaged.prepare();bad=slow_call();bad.head['magic']=7;shared.write_bytes(bad.bytes())
        damaged.finish();self.assertEqual(self.report()['finding'],dict(cause='unreadable',note='ValueError'))
        # A loader that could not be prepared, and a folder that cannot hold the file.
        for refused in (True,False):
            profile=new()
            if refused:profile.unavailable('Unsupported loader.')
            else:shared.mkdir()
            self.assertEqual(profile.prepare(),{});profile.started('game.exe');self.assertIsNone(profile.sampler);profile.poll();profile.finish()
            self.assertEqual(self.report()['finding']['cause'],'unavailable')
    def test_a_game_killed_during_a_copy_keeps_the_last_good_report(self):
        self.profile.prepare();shared=self.path/'frame-profile.bin';shared.write_bytes(slow_call().bytes());self.profile.poll()
        for torn in (dict(sequence=9),dict(magic=7)):
            half=slow_call();half.head.update(torn);shared.write_bytes(half.bytes())
            with mock.patch('time.sleep'):self.profile.update()
            self.assertEqual(self.report()['finding']['cause'],'call')


class LaunchContracts(unittest.TestCase):
    def test_the_option_is_boolean_and_launch_only(self):
        req={'format':1,'session_id':'0'*36,'renderer':'software','audio':False,'action':'launch'}
        for value in (True,False):validate_request(dict(req,frame_profile=value))
        for value in ('yes',None,1,[],{}):
            with self.assertRaises(ValueError):validate_request(dict(req,frame_profile=value))
        with self.assertRaises(ValueError):validate_request(dict(req,action='probe',frame_profile=True))

    def test_two_observers_share_one_new_import_section(self):
        raw=fixture();out=instrument(raw,(TRACE,PROFILE));rva,size=struct.unpack_from('<II',out,192)
        self.assertEqual((rva,size,out[512:1024]),(8192,80,raw[512:1024]))
        text=lambda at:out[at:out.index(b'\0',at)].decode()
        rows=[struct.unpack_from('<5I',out,1024+20*n) for n in range(4)];self.assertEqual(rows[3],(0,)*5)
        for (ilt,_,_,name,iat),(dll,symbol) in zip(rows[1:3],(TRACE,PROFILE)):
            self.assertEqual(text(1024+name-rva),'P:\\'+dll)
            for table in (ilt,iat):
                entry,end=struct.unpack_from('<II',out,1024+table-rva);self.assertEqual((entry%2,end),(0,0));self.assertEqual(text(1024+entry-rva+2),symbol)

    def test_a_loader_that_cannot_be_observed_still_starts(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);loader=folder/'xiloader.exe';loader.write_bytes(b'not a loader');import hashlib
            for dll,_ in (TRACE,PROFILE):(folder/dll).write_bytes(b'dll')
            manifest={'key_files':{'x':hashlib.sha256(loader.read_bytes()).hexdigest()}};notes=[]
            s=mock.Mock(req={'session_id':'0'*36,'frame_profile':True});profile=mock.Mock();profile.unavailable=notes.append
            with mock.patch.object(client_launch,'client_path',lambda _:loader),mock.patch.object(client_launch,'PROBE',folder),mock.patch.object(fp,'FrameProfile',return_value=profile):
                report={};self.assertEqual(client_launch.observe(s,report,manifest,'x'),(None,(profile,)))
                self.assertEqual((len(notes),report),(1,{}))
                # A missing component must not leave a temporary copy behind either.
                loader.write_bytes(fixture());manifest['key_files']['x']=hashlib.sha256(loader.read_bytes()).hexdigest();(folder/PROFILE[0]).unlink()
                self.assertEqual(client_launch.observe(s,report,manifest,'x')[0],None);self.assertEqual(list(folder.glob('lsb-startup-*')),[])
                (folder/PROFILE[0]).write_bytes(b'dll');s.req['startup_trace']=True
                copy,_=client_launch.observe(s,report,manifest,'x');self.assertEqual(set(report),{'startup_trace','frame_profile'})
                data=copy.read_bytes();self.assertTrue(b'startup-trace.dll' in data and b'frame-profile.dll' in data)


if __name__=='__main__':unittest.main()
