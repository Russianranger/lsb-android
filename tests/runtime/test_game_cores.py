"""The core for the game's main thread, against a small imitation of the kernel's files."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runtime'))
import frame_profile
import frame_rate as fr
import game_cores as gc

THOR={0:326,1:326,2:326,3:792,4:792,5:815,6:815,7:1024}  # three slow cores, four middle ones, one fast
ALL,REST=set(range(8)),set(range(7))
GAME,SERVER,TRACER,STRANGER=100,200,300,400


class Kernel:
    """Processes with their threads, the cores that each may use, and the core that it was on last."""
    def __init__(self,folder,speed=THOR,own='0-7'):
        self.proc,self.cpu,self.session,self.logs=(folder/n for n in ('proc','cpu','session','logs'))
        for path in (self.proc/'self',self.cpu,self.session,self.logs):path.mkdir(parents=True)
        (self.proc/'self/status').write_text('Name:\tpython3\nTracerPid:\t%d\nCpus_allowed:\tff\nCpus_allowed_list:\t%s\n'%(TRACER,own))
        for core,value in speed.items():
            freq=self.cpu/('cpu%d'%core)/'cpufreq';freq.mkdir(parents=True);(freq.parent/'cpu_capacity').write_text('%d\n'%value)
            for name,khz in (('cpuinfo_max_freq',value*3000),('scaling_max_freq',value*2000),('scaling_cur_freq',value*1000)):(freq/name).write_text('%d\n'%khz)
        self.may,self.moves,self.refuse={},[],set()
        for pid,name,threads in ((GAME,'lsb-startup-ab.',(100,101,102)),(SERVER,'wineserver',(200,)),(TRACER,'libproot.so',(300,)),(STRANGER,'xi_map',(400,401))):self.start(pid,name,threads)
    def start(self,pid,name,threads):
        for thread in threads:
            task=self.proc/str(pid)/'task'/str(thread);task.mkdir(parents=True);self.allow(thread,ALL,pid)
        (self.proc/str(pid)/'comm').write_text(name+'\n');self.on(pid,3)
    def on(self,pid,core,state='S'):(self.proc/str(pid)/'stat').write_text('%d (a b) c) %s '%(pid,state)+' '.join(['0']*35)+' %d 0 0\n'%core)
    def allow(self,thread,cores,pid=None):
        self.may[thread]=set(cores);folder=self.proc/str(thread);folder.mkdir(exist_ok=True)
        (folder/'status').write_text('Name:\tx\nCpus_allowed_list:\t%s\n'%','.join(map(str,sorted(cores))))
    def set(self,thread,cores):
        if thread in self.refuse:raise OSError(22,'Invalid argument')
        self.moves.append((thread,set(cores)));self.allow(thread,cores)


class Placement(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.folder=Path(folder.name);self.time=1000.0
        for patch in (mock.patch.object(gc.time,'monotonic',lambda:self.time),mock.patch.object(gc.os,'sched_getaffinity',side_effect=AssertionError('leaves out cores that are asleep'))):
            patch.start();self.addCleanup(patch.stop)
    def begin(self,wanted=True,name='k',**kernel):
        k=self.k=Kernel(self.folder/name,**kernel)
        for patch in (mock.patch.object(gc.os,'sched_setaffinity',k.set),mock.patch.object(frame_profile,'find_process',lambda name:self.found)):patch.start();self.addCleanup(patch.stop)
        self.found=GAME;self.cores=gc.GameCores('0'*36,wanted,k.session,k.logs,k.cpu,self.folder/'none',k.proc);return self.cores
    def later(self,seconds=2.0):self.time+=seconds;self.cores.poll();return self.k.may[GAME]
    def report(self):
        r=json.loads((self.k.logs/'game-cores.json').read_text());self.assertEqual((r['format'],r['session_id'],r['policy']),(1,'0'*36,'fixed_metadata_only'));return r

    def test_which_core_is_the_fast_one(self):
        self.assertEqual(gc.fastest(THOR),7)
        self.assertEqual(gc.fastest({**dict.fromkeys(range(6),3533),6:4320,7:4320}),7)  # two of them: one is for the game
        for equal in (dict.fromkeys(range(8),1024),{**dict.fromkeys(range(4),400),**dict.fromkeys(range(4,8),1024)},{0:1,1:2,2:3},{}):self.assertIsNone(gc.fastest(equal))
        self.assertEqual((gc.listed('0-4,6'),gc.listed('7\n'),gc.mask(REST),gc.unmask(0x5f)),({0,1,2,3,4,6},{7},127,[0,1,2,3,4,6]))
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(gc.speeds({0,1},Path(folder)),{})
            for core in (0,1):(Path(folder)/('cpu%d'%core)/'cpufreq').mkdir(parents=True);(Path(folder)/('cpu%d'%core)/'cpufreq/cpuinfo_max_freq').write_text('%d'%(core+5))
            self.assertEqual(gc.speeds({0,1},Path(folder)),{0:5,1:6})

    def test_the_game_gets_the_fast_core_for_itself(self):
        cores=self.begin();self.assertEqual((cores.prepare(),self.report()['state']),({'LSB_GAME_CORES':'7f'},'waiting'))
        self.found=None;cores.started('lsb-startup-ab.exe');self.later();self.assertEqual(self.k.moves,[])  # not there yet
        self.found=GAME;self.assertEqual(self.later(),{7})
        # Its other threads, Wine's server and this session's PRoot stay off that core. Nobody else is touched.
        self.assertEqual({t:self.k.may[t] for t in (101,102,SERVER,TRACER)},dict.fromkeys((101,102,SERVER,TRACER),REST))
        self.assertEqual((self.k.may[STRANGER],self.k.may[401]),(ALL,ALL));before=len(self.k.moves)
        self.k.on(GAME,7)
        for _ in range(9):self.later()
        self.assertEqual(len(self.k.moves),before)
        (self.k.session/'loader-process.json').write_text(json.dumps({'cores':{'awake':0x5f,'given':0x7f}}));cores.finish();r=self.report()
        self.assertEqual((r['state'],r['fast_core'],r['cores'],r['awake_at_start'],r['given']),('placed',7,list(range(8)),[0,1,2,3,4,6],list(range(7))))
        self.assertEqual((r['placed'],r['undone_by_system'],r['refused'],r['looks'],r['on_fast_core_percent'],r['main_thread_percent']),(1,0,0,10,90.0,{'7':90.0,'3':10.0}))
        self.assertEqual(r['clock_mhz'][-1],dict(cores=[7],top=3072,limit=[2048,2048],median=1024));self.assertEqual([c['cores'] for c in r['clock_mhz']],[[0,1,2],[3,4],[5,6],[7]]);self.assertNotIn('graphics',r)

    def test_a_new_thread_and_a_change_by_the_system_are_put_right(self):
        cores=self.begin();cores.started('x');self.later()
        self.k.allow(GAME,ALL);self.assertEqual(self.later(),{7})
        (self.k.proc/str(GAME)/'task/103').mkdir();self.k.allow(103,ALL);self.later(30);self.assertEqual(self.k.may[103],REST)
        cores.finish();self.assertEqual((self.report()['placed'],self.report()['undone_by_system']),(2,1))

    def test_heat_takes_the_core_away_until_the_device_is_cool(self):
        cores=self.begin();cores.started('x');self.assertEqual(self.later(),{7});heat=self.k.session/'heat'
        for status,want in (('1',{7}),('2',REST),('1',REST),('0',{7}),('bad',{7}),('4',REST),('0',{7})):
            heat.write_text(status);self.assertEqual(self.later(),want,status)
        cores.finish();r=self.report();self.assertEqual((r['released_for_heat'],r['hot_seconds'],r['undone_by_system']),(2,6,0))

    def test_a_core_that_is_held_back_is_no_longer_the_fastest(self):
        cores=self.begin();cores.started('x');self.assertEqual(self.later(),{7});limit=self.k.cpu/'cpu7/cpufreq/scaling_max_freq'
        # The others may run at two thirds of their speed: 543 against 1024 at its best.
        for share,want in ((.67,{7}),(.54,{7}),(.5,REST),(.55,REST),(.57,{7}),(.2,REST),(1,{7})):
            limit.write_text('%d\n'%(1024*3000*share));self.assertEqual(self.later(),want,share)
        limit.unlink();self.assertEqual(self.later(),{7})  # nothing known is nothing wrong
        cores.finish();r=self.report();self.assertEqual((r['released_for_limit'],r['limited_seconds'],r['released_for_heat'],r['hot_seconds'],r['undone_by_system']),(2,6,0,0,0))
        # From the start on, for example in a power mode that saves energy.
        slow=self.begin(name='slow');(self.k.cpu/'cpu7/cpufreq/scaling_max_freq').write_text('900000\n');slow.started('x');self.assertEqual(self.later(),REST);self.assertEqual(self.k.may[SERVER],REST)

    def test_a_recording_goes_without_it_for_some_seconds(self):
        cores=self.begin();cores.started('x');self.later();shared=self.k.session/'frame-rate.bin'
        def part(n):data=bytearray(fr.SIZE);data[fr.PART_AT]=n;shared.write_bytes(data)
        for n,want in ((0,{7}),(1,{7}),(2,REST),(0,{7})):part(n);self.assertEqual(self.later(.3),want)  # at once, not at the next look
        shared.write_bytes(b'');self.assertEqual(self.later(),{7})

    def test_the_search_starts_again_when_the_process_is_gone(self):
        cores=self.begin();cores.started('x');self.later()
        self.k.on(GAME,7,'Z');self.found=None;self.later();self.k.start(150,'lsb-startup-ab.',(150,));self.found=150;self.later();self.assertEqual(self.k.may[150],{7})

    def test_a_refusal_is_told_and_tried_again(self):
        cores=self.begin();cores.started('x');self.k.refuse={GAME};self.assertEqual(self.later(),ALL);cores.write();self.assertEqual(self.report()['state'],'refused')
        self.k.refuse=set();self.assertEqual(self.later(),{7});cores.finish();self.assertEqual((self.report()['state'],self.report()['refused']),('placed',1))

    def test_equal_cores_and_a_switched_off_setting_leave_it_to_the_system(self):
        for name,wanted,speed,state in (('a',True,dict.fromkeys(range(8),1024),'left_to_system'),('b',False,THOR,'switched_off')):
            cores=self.begin(wanted,name,speed=speed);self.assertEqual(cores.prepare(),{});cores.started('x')
            for _ in range(20):self.later()
            self.assertEqual(self.k.moves,[]);cores.finish();self.assertEqual((self.report()['state'],self.report()['requested'],self.report()['looks']),(state,wanted,20));self.assertEqual(self.report()['main_thread_percent'],{'3':100.0});self.assertNotIn('on_fast_core_percent',self.report())

    def test_nothing_here_can_stop_a_launch(self):
        cores=self.begin();cores.started('x')
        with mock.patch.object(cores,'place',side_effect=RuntimeError('x')):self.later()
        self.assertEqual(self.report()['state'],'stopped_RuntimeError');self.later();cores.finish()
        never=self.begin(name='never');never.finish();self.assertEqual(self.report()['state'],'not_started')
        with mock.patch.object(gc.json,'dumps',side_effect=TypeError):never.write()


if __name__=='__main__':unittest.main()
