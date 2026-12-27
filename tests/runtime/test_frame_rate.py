"""The launcher's side of the frame rate control; the game side runs in tests/windows."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'runtime'),str(ROOT/'tests/runtime')]
import client_launch
import frame_profile
import frame_rate as fr
from startup_image import OBSERVERS,PROFILE,RATE,TRACE
from supervisor import display_rates,validate_request
from test_startup_image import fixture

SECOND=10_000_000  # clock ticks


class Report:
    """The game's side of the shared file: a minute in play, with some seconds at 30."""
    def __init__(self,seconds=60,at_30=(),state=31,unavailable=0,**fields):
        self.fields=dict(magic=fr.MAGIC,version=fr.VERSION,size=fr.SIZE,sequence=2,mode=2,heat=0,frame_ns=0,steer=0,process=7,thread=8,
                         state=state,unavailable=unavailable,target=1,hold=0,world=1,first=2,windows=seconds,events=0,loads=1,repaired=0,
                         late30=0,late60=0,short=500,full=3,margin=300_000,oversleep=120_000,failures=0,unused=0,second=SECOND,played=0,moved=0)
        self.frames,self.times,self.works=[0,0],[0,0],[0,0]
        self.work,self.whole=([[0]*fr.BUCKETS for _ in range(2)] for _ in range(2))
        self.rows,self.events=[],[]
        for n in range(seconds):
            fast=n not in at_30;count,work=(60,800) if fast else (30,2200)
            self.rows.append((1000,work,1700 if fast else 3400,count,0,60 if fast else 30,0 if fast else 3,60,0))
            self.frames[fast]+=count;self.times[fast]+=SECOND;self.works[fast]+=count*work*SECOND//100_000
            self.work[fast][min(63,work//50)]+=count;self.whole[fast][16 if fast else 33]+=count
        self.fields.update(played=seconds*SECOND,moved=seconds*SECOND,**fields)
        self.chores=dict.fromkeys(fr.CHORE_FIELDS,0);self.crash=[(0,0,0,0)]
    def change(self,window,to,hold):self.events.append((window,to,hold,432,2150,0));self.fields['events']+=1
    def bytes(self):
        data=fr.HEADER.pack(*self.fields.values())+fr.TOTALS.pack(*self.frames,*self.times,*self.works)
        data+=fr.HISTOGRAMS.pack(*self.work[0],*self.work[1],*self.whole[0],*self.whole[1])
        rows=[(0,)*9]*fr.WINDOWS
        for n,row in enumerate(self.rows):rows[n%fr.WINDOWS]=row
        events=[(0,)*6]*fr.EVENTS
        for n,event in enumerate(self.events):events[n%fr.EVENTS]=event
        return data+b''.join(fr.WINDOW.pack(*r) for r in rows)+b''.join(fr.EVENT.pack(*e) for e in events)+fr.CHORES.pack(*self.chores.values(),0,0)+(
            fr.CRASH.pack(*self.crash[0])+b''.join(fr.PLACE.pack(*place) for place in self.crash[1:])).ljust(fr.SIZE-fr.CRASH_AT,b'\0')


class Reading(unittest.TestCase):
    def test_both_sides_agree_on_the_layout(self):
        source=(ROOT/'windows/frame-rate.c').read_text()
        value=lambda name:int(re.search(r'#define '+name+r' (0x[0-9a-f]+|\d+)u',source)[1],0)
        self.assertEqual((fr.MAGIC,fr.VERSION,fr.WINDOWS,fr.EVENTS,fr.BUCKETS),tuple(value('FR_'+n) for n in ('MAGIC','VERSION','WINDOWS','EVENTS','BUCKETS')))
        self.assertIn('sizeof(Report)==%d'%fr.SIZE,source);self.assertIn('offsetof(Report,mode)==%d'%fr.CONTROL_AT,source)
        self.assertIn('offsetof(Report,work_half_ms)==%d'%(fr.HEADER.size+fr.TOTALS.size),source)
        self.assertIn('offsetof(Report,chores)==%d'%fr.CHORES_AT,source);self.assertIn('offsetof(Report,crash)==%d'%fr.CRASH_AT,source)
        note=(ROOT/'windows/crash-note.h').read_text();self.assertIn('#define CRASH_PLACES %du'%fr.PLACES,note)
        self.assertIn('sizeof(CrashNote)==%d'%(fr.SIZE-fr.CRASH_AT),note);self.assertIn('enum {CRASH_READING=1,CRASH_WRITING=2,CRASH_RUNNING=4,CRASH_NEAR_ZERO=8,CRASH_MAIN_THREAD=16}',note)
        java=(ROOT/'app/src/main/java/io/github/russianranger/lsb/FrameRateControl.java').read_text();self.assertIn('BYTES = %d,'%fr.SIZE,java)
        fields=re.search(r'typedef struct \{([^}]*)\} Chores;',source)[1].replace('uint32_t','').replace(';',',')
        self.assertEqual([f.strip() for f in fields.split(',') if f.strip()],[*fr.CHORE_FIELDS,'unused[2]'])
        parts=re.search(r'enum \{(CHORE_NETWORK[^}]*)\}',(ROOT/'windows/game-chores.h').read_text())[1]
        self.assertEqual(parts,'CHORE_NETWORK=1,CHORE_WINDOW=2,CHORE_INPUT=4,CHORE_LOCKS=8')
        self.assertIn('enum {MODE_30,MODE_60,MODE_AUTO,MODES}',source);self.assertEqual(fr.MODES,{'30':0,'60':1,'auto':2})
        names=re.search(r'enum \{(STATE_LOADED[^}]*)\}',source)[1].split(',')
        self.assertEqual([int(n.split('=')[1]) for n in names],[fr.LOADED,fr.ATTACHED,fr.WORLD_KNOWN,fr.SHORT_WAITS,fr.PACING,fr.FINISHED])
        self.assertEqual(len(re.search(r'enum \{(OK,[^}]*)\}',source)[1].split(',')),len(fr.UNAVAILABLE))
        self.assertEqual(len(re.search(r'enum \{(HOLD_NONE[^}]*)\}',source)[1].split(',')),len(fr.HOLDS))

    def test_a_session_is_told_in_numbers(self):
        report=Report(at_30=range(20,40),hold=0);report.change(20,30,3);report.change(40,60,0)
        r=fr.analyse(report.bytes())
        self.assertEqual((r['state'],r['mode'],r['hot'],r['lobby_known']),('pacing','auto',False,True))
        self.assertEqual((r['at_60']['seconds'],r['at_60']['fps'],r['at_60']['work_ms']['average']),(40,60.0,8.0))
        self.assertEqual((r['at_30']['seconds'],r['at_30']['fps'],r['at_30']['work_ms']['average']),(20,30.0,22.0))
        self.assertEqual((r['at_60']['work_ms']['most'],r['at_30']['frame_ms_most']),(8.5,34))
        self.assertEqual((r['world_speed_percent'],r['loading_frames'],r['waits']['short']),(100.0,1,500))
        self.assertEqual([(c['second'],c['target'],c['reason']) for c in r['changes']],[(20,30,'too_slow'),(40,60,'fits_again')])
        self.assertEqual((len(r['timeline']),r['timeline'][0][:3],r['timeline'][25][:3]),(60,[1,60,60.0],[1,30,30.0]))
        self.assertEqual((r['now']['target'],r['now']['fps'],r['now']['work_ms']),(60,60.0,8.0))
        json.dumps(r)

    def test_a_long_session_stays_small_and_keeps_its_end(self):
        report=Report(seconds=4000,at_30=range(3990,4000),target=0,hold=4,heat=1)
        r=fr.analyse(report.bytes());self.assertLessEqual(len(r['timeline']),60);self.assertLess(len(json.dumps(r)),6000)
        self.assertEqual((r['now']['target'],r['now']['hold'],r['now']['fps'],r['hot']),(30,'heat',30.0,True))
        self.assertEqual(sum(step[0] for step in r['timeline']),fr.WINDOWS)

    def test_what_the_client_no_longer_asks_for_is_counted(self):
        # Also with a client whose pacing is not known: this part does not depend on it.
        for report in (Report(),Report(seconds=0,state=1,unavailable=2)):
            report.chores.update(state=1|2|8,net_asked=9,net_kept=640,net_slowest_us=47250,net_refreshed=55,metric_asked=3,metric_kept=900,metric_slowest_us=3050,
                                 locks=5,lock_kernel=1500,lock_quick=90000,lock_shared=1)
            r=fr.analyse(report.bytes())['chores']
            self.assertEqual(r['network'],dict(active=True,asked=9,from_memory=640,slowest_ms=47.25,refreshed=55))
            self.assertEqual(r['window'],dict(active=True,asked=3,from_memory=900,slowest_ms=3.05));self.assertEqual(r['input'],dict(active=False,asked=0,left_out=0))
            self.assertEqual(r['locks'],dict(active=True,found=5,through_kernel=1500,without_kernel=90000,shared=1))

    def test_an_unknown_client_has_a_reason_and_no_numbers(self):
        for code in range(1,len(fr.UNAVAILABLE)):
            r=fr.analyse(Report(seconds=0,state=1,unavailable=code).bytes());self.assertEqual(r['state'],'unavailable');self.assertTrue(r['reason'].endswith('.'))
            self.assertNotIn('at_60',r)
        self.assertEqual(fr.analyse(Report(seconds=0,state=1,unavailable=99).bytes())['reason'],'Unknown reason 99.')
        # Loaded, but the game has not reached its frames yet.
        report=fr.analyse(Report(seconds=0,state=3).bytes());idle=report.pop('chores')
        self.assertEqual(report,dict(state='attached',mode='auto',hot=False));self.assertFalse(any(part['active'] for part in idle.values()))

    def test_the_last_error_names_places_in_modules_and_nothing_else(self):
        self.assertNotIn('last_error',fr.analyse(Report().bytes()))
        report=Report(seconds=0,state=3);report.crash=[(2,0xc0000005,1|8|16,3),(b'FFXiMain.dll',0x312f87),(b'',0),(b'd3d8.dll',0x1c)]
        self.assertEqual(fr.analyse(report.bytes())['last_error'],dict(code='c0000005',at='FFXiMain.dll+0x312f87',callers=['outside','d3d8.dll+0x1c'],
                         access='read',near_zero=True,game_thread=True,errors_seen=2))
        report.crash=[(1,0xc0000094,0,99)]+[(b'C:\\Users\\name',1),(b'a b',2)]+[(b'x'*24,3)]*6
        self.assertEqual(fr.analyse(report.bytes())['last_error'],dict(code='c0000094',at='outside',callers=['outside']*7,access=None,near_zero=False,game_thread=False,errors_seen=1))
        report.crash=[(1,0xc00000fd,16,0)];self.assertEqual(fr.analyse(report.bytes())['last_error']['at'],'unknown')


class Lifecycle(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.path=Path(folder.name);self.shared=self.path/'frame-rate.bin'
    def new(self,mode='auto'):return fr.FrameRate('0'*36,mode,self.path,self.path)
    def report(self):
        r=json.loads((self.path/'frame-rate.json').read_text());self.assertEqual((r['format'],r['session_id'],r['policy']),(1,'0'*36,'fixed_metadata_only'));return r

    def test_the_game_finds_the_chosen_rate_in_the_file(self):
        for mode,number in fr.MODES.items():
            rate=self.new(mode);self.assertEqual(self.report()['state'],'not_started')
            self.assertEqual(rate.prepare(),{'LSB_FRAME_RATE':'Z:'+str(self.shared).replace('/','\\')})
            data=self.shared.read_bytes();self.assertEqual((len(data),struct.unpack_from('<3Ii',data,16)),(fr.SIZE,(number,0,0,0)))
            self.assertEqual(data[:16]+data[32:],bytes(fr.SIZE-16));self.assertEqual((self.report()['state'],self.report()['requested']),('waiting',mode))
            rate.finish();self.assertFalse(self.shared.exists());self.assertEqual(self.report()['state'],'not_loaded')

    def test_reports_follow_the_game_and_survive_its_end(self):
        rate=self.new();rate.prepare();rate.started('game.exe',False)
        self.shared.write_bytes(Report().bytes());rate.poll();self.assertEqual(self.report()['state'],'waiting')  # not on every pass
        rate.written-=rate.INTERVAL;rate.poll();self.assertEqual(self.report()['at_60']['fps'],60.0)
        torn=Report(sequence=3);torn.fields['magic']=5;self.shared.write_bytes(torn.bytes())
        rate.update();self.assertEqual(self.report()['at_60']['fps'],60.0)
        self.shared.write_bytes(b'short');rate.finish();self.assertEqual(self.report()['at_60']['fps'],60.0)
        self.assertFalse(self.shared.exists());before=(self.path/'frame-rate.json').read_bytes();rate.finish();self.assertEqual((self.path/'frame-rate.json').read_bytes(),before)

    def test_the_first_report_does_not_wait_for_an_older_machine(self):
        # A machine that has just started: its clock is still below the usual pause.
        rate=self.new();rate.prepare();self.shared.write_bytes(Report().bytes())
        with mock.patch.object(fr.time,'monotonic',return_value=3.0):rate.poll()
        self.assertEqual(self.report()['at_60']['fps'],60.0)

    def test_a_crash_is_told_with_its_place(self):
        rate=self.new();rate.prepare();report=Report();tell=lambda code:client_launch.stopped_by_itself({'child_exit':code},(rate,mock.Mock(spec=['finish'])))
        report.crash=[(3,0xc0000005,2|16,2),(b'FFXiMain.dll',0x1234),(b'd3d8.dll',7)];self.shared.write_bytes(report.bytes())
        self.assertEqual(tell(0xc0000005),'The game stopped by itself (error c0000005 at FFXiMain.dll+0x1234). Start it again. If it happens again, export Diagnostics.')
        # An error that the game had survived earlier is not the reason for another one.
        self.assertIn('(error c0000094).',tell(0xc0000094))
        for code in (0,1,0xc0000135,None,'c0000005'):self.assertIsNone(tell(code))
        self.shared.write_bytes(b'short');self.assertIn('(error c0000005).',tell(0xc0000005));rate.finish();self.assertIn('(error c0000005).',tell(0xc0000005))
        report.crash=[(1,0xc0000005,4|8|16,1),(b'',0)];rate=self.new();rate.prepare();self.shared.write_bytes(report.bytes());self.assertIn('(error c0000005).',tell(0xc0000005))

    def test_a_copy_in_progress_is_read_again(self):
        self.shared.write_bytes(Report(sequence=3).bytes())
        def written(_):self.shared.write_bytes(Report(sequence=4,seconds=30).bytes())
        with mock.patch.object(fr.time,'sleep',side_effect=written) as wait:data=fr.snapshot(self.shared)
        self.assertEqual((wait.call_count,fr.analyse(data)['at_60']['seconds']),(1,30))
        self.assertIsNone(fr.snapshot(self.path/'missing'));self.shared.write_bytes(bytes(fr.SIZE));self.assertIsNone(fr.snapshot(self.shared))

    def test_every_failure_leaves_the_game_at_30(self):
        for refused in (True,False):  # a loader that could not be prepared, and a folder that cannot hold the file
            rate=self.new()
            if refused:rate.unavailable('Unsupported loader.')
            else:self.shared.mkdir()
            self.assertEqual(rate.prepare(),{});rate.started('game.exe');rate.poll();rate.finish();self.assertEqual(self.report()['state'],'unavailable')


class Launch(unittest.TestCase):
    REQUEST={'format':1,'session_id':'0'*36,'renderer':'software','audio':False,'action':'launch'}
    def test_the_choice_is_one_of_four_and_launch_only(self):
        for value in ('client','30','60','auto'):self.assertEqual(validate_request(dict(self.REQUEST,frame_rate=value))['frame_rate'],value)
        for value in ('90',60,None,True,'',[],{}):
            with self.assertRaises(ValueError):validate_request(dict(self.REQUEST,frame_rate=value))
        with self.assertRaises(ValueError):validate_request(dict(self.REQUEST,action='probe',frame_rate='60'))

    def test_the_display_takes_each_frame_of_a_paced_game_at_once(self):
        self.assertEqual(display_rates({}),(30,30));self.assertEqual(display_rates({'display_fps':60,'frame_rate':'client'}),(60,60))
        for value in ('30','60','auto'):self.assertEqual(display_rates({'display_fps':30,'frame_rate':value}),(60,120))
        bridge=(ROOT/'native/presentation/x11-frame-bridge.c').read_text();self.assertIn('fps!=120',bridge)

    def test_each_part_loads_only_when_it_is_asked_for(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);loader=folder/'xiloader.exe';loader.write_bytes(fixture())
            manifest={'key_files':{'x':hashlib.sha256(loader.read_bytes()).hexdigest()}}
            for dll,_ in OBSERVERS:(folder/dll).write_bytes(dll.encode())
            def launch(**request):
                s=mock.Mock(req=dict(session_id='0'*36,**request));report={};made={}
                def part(name):
                    def make(*args):made[name]=mock.Mock(args=args);return made[name]
                    return make
                with mock.patch.object(client_launch,'client_path',lambda _:loader),mock.patch.object(client_launch,'PROBE',folder),\
                        mock.patch.object(fr,'FrameRate',part('rate')),mock.patch.object(frame_profile,'FrameProfile',part('profile')):
                    copy,helpers=client_launch.observe(s,report,manifest,'x')
                self.assertEqual(helpers,tuple(made.values()));data=copy.read_bytes() if copy else b''
                if copy:copy.unlink()
                self.assertEqual(list(folder.glob('lsb-startup-*')),[])
                return [dll for dll,_ in OBSERVERS if b'P:\\'+dll.encode() in data],report,made
            for value in ({},{'frame_rate':'client'}):self.assertEqual(launch(**value),([],{},{}))
            loaded,report,made=launch(frame_rate='auto');self.assertEqual((loaded,set(report),made['rate'].args),(['frame-rate.dll'],{'frame_rate'},('0'*36,'auto')))
            self.assertEqual(report['frame_rate']['observer_sha256'],hashlib.sha256(b'frame-rate.dll').hexdigest())
            loaded,report,made=launch(frame_rate='60',frame_profile=True,startup_trace=True)
            self.assertEqual((loaded,set(report),list(made)),([dll for dll,_ in (TRACE,RATE,PROFILE)],{'startup_trace','frame_rate','frame_profile'},['rate','profile']))
            # One missing part takes only itself out, and the game still starts.
            (folder/RATE[0]).unlink();loaded,report,made=launch(frame_rate='60',frame_profile=True)
            self.assertEqual((loaded,set(report)),(['frame-profile.dll'],{'frame_profile'}));made['rate'].unavailable.assert_called_once();made['profile'].unavailable.assert_not_called()
            (folder/RATE[0]).write_bytes(b'dll');loader.write_bytes(b'not a loader');manifest['key_files']['x']=hashlib.sha256(loader.read_bytes()).hexdigest()
            loaded,report,made=launch(frame_rate='60',frame_profile=True);self.assertEqual((loaded,report),([],{}))
            for part in made.values():part.unavailable.assert_called_once()


if __name__=='__main__':unittest.main()
