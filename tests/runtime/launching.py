"""Real Wine/PRoot launch supervision with synthetic PE32 loader; no server/game."""
import os
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

sys.path.insert(0,'/opt/lsb')
from supervisor import Supervisor

SESSION=Path('/session');LOGS=Path('/logs');CLIENT=Path('/client')
PAYLOAD=b'LSBLOGIN1\n127.0.0.1\nLSB_private_account\nLSB "quoted" & % ! \\ tail\\\n'
REJECTIONS={'reject-credentials':('1','login_invalid_credentials'),
            'reject-active':('2','login_already_active'),
            'reject-version':('3','login_version_mismatch'),
            'connect-failure':('4','connection_failed'),
            'reject-zero-exit':('0','login_rejected')}
POST_LOGIN={'post-login-pol':('p','polcore_initialization_failed'),
            'post-login-ffxi':('f','ffxi_initialization_failed'),
            'post-login-early-exit':('0','closed_before_game_window')}
STARTUP={'trace-ok':('s',0),'trace-fail':('f',0x80004005),'trace-sfalse':('n',1),
         'trace-inner':('m',0x8007000e),'trace-data':('d',0),'trace-exception':('x',None),'trace-stop':('h',None),
         'trace-off':('f',0x80004005)}
# Eight seconds of frames from the synthetic game, with one slow call about once
# a second. The value turns the startup trace on in the same launch.
PROFILE={'profile':False,'profile-with-trace':True}

# The synthetic game's own pacer with the frame rate control: the chosen rate,
# and whether both recorders run in the same launch. Without the control, the
# last case shows what that pacer does by itself.
RATE={'rate-60':('60',True),'rate-auto':('auto',False),'rate-30':('30',True),'rate-client':('client',False),'rate-crash':('60',True)}
# These ask for the two speed-ups as well. With a recorder, the first comparison
# starts after nine seconds in the world, so the last two seconds belong to it.
FASTER=('rate-60','rate-auto')


def check_cores(case,request,report):
    """Every launch hands all cores to the game, and says where the game was."""
    placed=json.loads((LOGS/'game-cores.json').read_text())
    if 'process' in report: # a stop can come before the first of these
        cores=report['process']['cores'];assert cores['awake'] and cores['given'] and (placed['state']=='placed' or not cores['awake']&~cores['given']),(cores,placed)
    assert placed['session_id']==request['session_id'] and placed['policy']=='fixed_metadata_only' and placed['requested']==(case in FASTER),placed
    # Test machines have equal cores, where the system already chooses well.
    assert placed['state'] in (('left_to_system','placed') if case in FASTER else ('switched_off',)) and not placed['refused'] and placed['cores'],placed
    if case in RATE:print(case,json.dumps(placed),flush=True);assert placed['looks']>3 and sum(placed['main_thread_percent'].values())>99,placed


def check_rate(case,request,report):
    """The game is the judge: its own clock, frame count and world step."""
    seen=json.loads((SESSION/'rate-fixture.json').read_text());lobby,play=seen['lobby'],seen['play'];print(case,seen,flush=True)
    # The client's own pacer never makes up for a late frame. In the lobby's two seconds, one costs a percent.
    assert 27<lobby['fps']<31 and (.94 if case=='rate-client' else .97)<lobby['world']<1.03,seen
    path=LOGS/'frame-rate.json'
    if case=='rate-client':
        assert seen['divisor']==2 and 25<play['fps']<31 and 'frame_rate' not in report,(seen,report)
        assert not path.exists() or json.loads(path.read_text())['session_id']!=request['session_id'],'the control was loaded without a request'
        return
    rate=json.loads(path.read_text());print(case,json.dumps({k:v for k,v in rate.items() if k!='timeline'}),flush=True)
    assert rate['session_id']==request['session_id'] and rate['policy']=='fixed_metadata_only' and rate['requested']==RATE[case][0],rate
    assert rate['state']=='pacing' and rate['first_divisor']==2 and rate['lobby_known'] and not rate['failures'],rate
    # Real time decides how far the world moves, also with a 60 ms stall each second.
    assert seen['divisor']==0 and .99<play['world']<1.01 and 99<rate['world_speed_percent']<101,(seen,rate)
    if case=='rate-30':assert 27.5<play['fps']<30.5 and 'at_60' not in rate,(seen,rate)
    else:assert play['fps']>50 and rate['at_60']['fps']>50 and rate['at_30']['seconds']>=1,(seen,rate)
    # One late frame a second is the stall itself.
    if os.environ.get('LSB_TEST_PACING')!='loose':assert rate.get('at_60',rate['at_30'])['late_percent']<5,rate
    # What the client asks for again and again is answered inside the game, also with both recorders around it.
    regular=rate['chores'];assert all(part['active'] for part in regular.values()),regular
    assert regular['network']['from_memory']>=15 and regular['network']['refreshed']>=1 and regular['window']['from_memory']>=100,regular
    assert regular['input']['left_out']>=100 and regular['locks']['found']==3 and regular['locks']['without_kernel']>=1000 and not regular['locks']['shared'],regular
    assert report['frame_rate']['policy']=='temporary_import_copy',report
    assert not (SESSION/'frame-rate.bin').exists(),'shared settings were not removed'
    if RATE[case][1]:
        # Its wait has to count as waiting, and the slow call must still be found. It need not
        # come first: a busy machine can wake a sleeper late as well.
        frames=json.loads((LOGS/'frame-profile.json').read_text())
        assert frames['session_id']==request['session_id'] and not frames['errors'] and frames['stall_ms_at_60']==28,frames
        slow=[c for c in frames['suspects'] if c['call'].endswith('!WaitForSingleObject')]
        assert slow and 950<=slow[0]['slow_every_ms']<=1500 and slow[0]['max_ms']>=50,frames['suspects']
        assert any(c['call']=='frame-rate.dll!Sleep' and c['waits'] for c in frames['busiest_calls']),frames['busiest_calls']
        assert report['startup_trace']['policy']=='temporary_import_copy',report
        assert frames['normal_frame_ms']['sleep']>5 and frames['normal_frame_ms']['own_code']<8,frames['normal_frame_ms']
        # The seconds of a comparison stay out of the recorder's numbers, and nothing is compared without a speed-up.
        assert (frames.get('frames_left_out_to_compare',0)>20)==(case in FASTER),frames
    (LOGS/('launch-'+case+'-rate.json')).write_text(json.dumps(dict(rate,fixture=seen),indent=2))


def check_crash(case,request,report,state):
    """The game stops by itself, with both recorders on. The message has to name the place."""
    rate=json.loads((LOGS/'frame-rate.json').read_text());note=rate['last_error'];print(case,note,flush=True)
    assert rate['session_id']==request['session_id'] and state['phase']=='error' and report['process']['child_exit']==0xc0000005,(state,report)
    assert note['code']=='c0000005' and note['near_zero'] and note['game_thread'] and note['at'].startswith('client-com-stub.dll+0x'),note
    assert len(note['callers'])>=3 and note['callers'][0].startswith('client-com-stub.dll+0x'),note
    assert report['failure_reason']=='game_crashed' and state['error']==report['message'],(state,report)
    assert report['message']=='The game stopped by itself (error c0000005 at '+note['at']+'). Start it again. If it happens again, export Diagnostics.',report
    assert not (SESSION/'frame-rate.bin').exists() and not (SESSION/'frame-profile.bin').exists(),'shared reports were not removed'


def check_profile(case,request,report):
    """The report has to name the slow call, with everything else kept intact."""
    frames=json.loads((LOGS/'frame-profile.json').read_text())
    assert frames['session_id']==request['session_id'] and frames['policy']=='fixed_metadata_only',frames
    assert {'loaded','main_imports','device'}<=set(frames['state']) and not frames['errors'],frames
    assert frames['frames']>=100 and frames['stalled_frames']>=3 and frames['loading_frames']>=1,frames
    finding=frames['finding']
    assert finding['cause']=='call' and finding['call'].endswith('!WaitForSingleObject'),finding
    assert finding['caller'].startswith('FFXiMain+0x') and finding['explains_percent']>=70,finding
    named=next(r for r in frames['suspects'] if r['call']==finding['call'])
    assert 950<=named['slow_every_ms']<=1500 and named['ms_per_stall']>=50,named
    kernel=frames['kernel'];assert kernel['available'] and kernel['during_stalls']['blocked_percent']>=50,kernel
    assert report['frame_profile']['policy']=='temporary_import_copy',report
    assert ('startup_trace' in report)==PROFILE[case],report
    # The wrapped module still returned its own result and error code.
    fixture=json.loads((SESSION/'startup-fixture.json').read_text())
    assert fixture=={'hresult':0,'last_error':1234},fixture
    assert not (SESSION/'frame-profile.bin').exists(),'shared report was not removed'
    (LOGS/('launch-'+case+'-frames.json')).write_text(json.dumps(frames,indent=2))


def main():
    (SESSION/'stop').unlink(missing_ok=True)
    setup=Supervisor({'format':1,'engine':os.environ.get('LSB_TEST_ENGINE','box64'),'session_id':str(uuid.uuid4()),'renderer':'software','audio':False,'action':'check-launcher'})
    try:
        setup.wait(setup.spawn(setup.wine_command(r'Z:\fixtures\display-config.exe'),'display-config.log'),90,'Synthetic display configuration checks')
        setup.wait(setup.spawn(setup.wine_command(r'Z:\fixtures\version-registry.exe',r'Z:\session\version-fixture.bin'),'version-registry.log'),90,'Synthetic version registry checks')
    finally:setup.stop()
    manifest=json.loads((SESSION/'client-manifest.json').read_text())
    manifest['key_files'].pop(manifest['loader'])
    manifest['loader']='FINAL FANTASY XI/boot loader/xiloader.exe'
    loader=CLIENT/manifest['loader'];loader.parent.mkdir(exist_ok=True)
    for case in ['launch','relaunch','windowed-existing','restore-display','window-idle','window-stop','window-crash','version-repair','version-preserved','startup-diagnostics','startup-exception','exit-failure','stop','missing-dependency','check-only',*REJECTIONS,*POST_LOGIN,*STARTUP,*PROFILE,*RATE]:
        for path in [SESSION/'stop',SESSION/'status.json',SESSION/'loader-process.json',SESSION/'loader-check.json',SESSION/'login-fixture.json',CLIENT/'launch-fail',CLIENT/'launch-hang',CLIENT/'login-reject',CLIENT/'post-login']:
            path.unlink(missing_ok=True)
        for path in [CLIENT/'startup-result',SESSION/'startup-fixture.json']:path.unlink(missing_ok=True)
        for path in [CLIENT/'window-hold',CLIENT/'window-crash']:path.unlink(missing_ok=True)
        shutil.copyfile('/fixtures/login-missing.exe' if case=='missing-dependency' else '/fixtures/login-stub.exe',loader)
        manifest['key_files'][manifest['loader']]=hashlib.sha256(loader.read_bytes()).hexdigest()
        (SESSION/'client-manifest.json').write_text(json.dumps(manifest))
        request={'format':1,'engine':os.environ.get('LSB_TEST_ENGINE','box64'),'session_id':str(uuid.uuid4()),'renderer':'software','audio':False,'action':'check-launcher' if case=='check-only' else 'launch'}
        if request['engine']=='fex':request['fex_x87']=case=='relaunch' or case in RATE
        if case in ('launch','windowed-existing'):request['display_profile']='windowed720'
        if case=='relaunch':request['borderless']=False
        if case=='window-idle':request['display_profile']='windowed540'
        elif case=='restore-display':request['display_profile']='restore'
        if case in STARTUP:
            request['startup_trace']=case!='trace-off'
            (CLIENT/'startup-result').write_text(STARTUP[case][0])
            if case=='trace-data':(CLIENT/'FINAL FANTASY XI'/'patch.ver').write_bytes(b'hello')
        if case in PROFILE:
            request['frame_profile']=True
            if PROFILE[case]:request['startup_trace']=True
            (CLIENT/'startup-result').write_text('p')
        if case in RATE:
            request.update(frame_rate=RATE[case][0],frame_profile=RATE[case][1],startup_trace=RATE[case][1])
            if case in FASTER:request.update(quick_visibility=True,fast_core=True)
            (CLIENT/'startup-result').write_text('k' if case=='rate-crash' else 'r')
        if case=='version-repair':shutil.copyfile(SESSION/'version-fixture.bin',CLIENT/'FINAL FANTASY XI'/'patch.ver')
        (SESSION/'request.json').write_text(json.dumps(request))
        if case=='exit-failure':(CLIENT/'launch-fail').touch()
        if case=='stop':(CLIENT/'launch-hang').touch()
        if case in REJECTIONS:(CLIENT/'login-reject').write_text(REJECTIONS[case][0])
        if case in POST_LOGIN:(CLIENT/'post-login').write_text(POST_LOGIN[case][0])
        if case=='startup-diagnostics':(CLIENT/'post-login').write_text('d')
        if case=='startup-exception':(CLIENT/'post-login').write_text('e')
        if case.startswith('window-'):
            (CLIENT/'window-hold').touch()
            if case=='window-crash':(CLIENT/'window-crash').touch()
        p=subprocess.Popen(['python3','/opt/lsb/supervisor.py'],stdin=subprocess.PIPE)
        p.stdin.write(PAYLOAD if case!='check-only' else b'');p.stdin.close()
        frozen=None
        if case.startswith('window-'):
            deadline=time.monotonic()+180
            while p.poll() is None and time.monotonic()<deadline:
                try:
                    current=json.loads((SESSION/'loader-process.json').read_text())
                    observation=current.get('observation',{})
                    published=json.loads((LOGS/'client-launch.json').read_text())
                    # Stop tests this state after the supervisor has consumed it.
                    # Native receipt publication can precede its 300 ms poll;
                    # stopping in that gap tests the separate early-Stop path.
                    acknowledged=published.get('session_id')==request['session_id'] and published.get('process')==current
                    if current.get('phase')=='running' and observation.get('complete') and acknowledged:
                        assert observation['policy']=='startup_only' and observation['ffxi_window_seen'],current
                        assert 'FFXiMain.dll' in observation['modules_seen'],current
                        if case=='window-idle':
                            assert current['game_window']['state']=='applied',current
                            assert current['game_window']['after']['client_x']==current['game_window']['after']['client_y']==0,current
                        frozen=(SESSION/'loader-process.json').read_bytes()
                        break
                except (OSError,ValueError):pass
                time.sleep(.1)
            assert frozen is not None and p.poll() is None,'startup observation did not complete'
            if case=='window-idle':
                # More than two former three-second intervals. Compare the full
                # receipt, not just cumulative booleans, to catch continued work.
                time.sleep(7)
                assert p.poll() is None,'healthy child was terminated after observing its window'
                assert (SESSION/'loader-process.json').read_bytes()==frozen,'launcher kept scanning during gameplay'
            if case=='window-stop':(SESSION/'stop').touch()
            else:(CLIENT/'window-hold').unlink()
        if case in ('stop','trace-stop'):
            deadline=time.monotonic()+180
            while p.poll() is None and time.monotonic()<deadline:
                try:
                    if case=='trace-stop':
                        current=json.loads((LOGS/'client-launch.json').read_text())
                        rows=current.get('startup_diagnostics',{}).get('records',[])
                        if current.get('session_id')==request['session_id'] and any(r.get('event')=='game_start_enter' for r in rows):break
                    elif json.loads((SESSION/'loader-process.json').read_text()).get('phase')=='running':break
                except (OSError,ValueError):pass
                time.sleep(.2)
            assert p.poll() is None and (SESSION/'loader-process.json').exists(),'loader did not start before Stop'
            (SESSION/'stop').touch()
        p.wait(timeout=90 if case in REJECTIONS else 300)
        state=json.loads((SESSION/'status.json').read_text());report=json.loads((LOGS/'client-launch.json').read_text())
        assert report['session_id']==request['session_id'] and report['generation']==manifest['generation'],report
        assert report['authentication_verified'] is False and report['world_entry_verified'] is False
        if case in ('launch','relaunch','windowed-existing','restore-display'):
            assert p.returncode==0 and state['phase']=='completed' and report['status']=='exited',state
            if request['engine']=='fex':
                assert state['fex_launch_cpu_features']==dict(three_dnow=False,sse2=True,windows_api_matches_cpuid=True,parent_child_agree=True),state
                arithmetic=state['fex_launch_arithmetic']
                assert arithmetic['mode']==('strict64' if case=='relaunch' else 'full80') and arithmetic['child_environment_verified'],arithmetic
            assert report['process']['child_exit']==0
            observed=report['process']['observation']
            assert observed['ffxi_window_seen'] and 'FFXiMain.dll' in observed['modules_seen'],observed
            # The final poll can race normal DLL teardown: Module32First then
            # returns ERROR_NO_MORE_FILES (18) even though earlier samples saw
            # FFXiMain and the game window. Keep that code in the receipt.
            assert observed['samples']>0 and observed['module_error'] in (0,18) and observed['window_error']==0,observed
            window=report['process']['game_window']
            assert window['policy']=='startup_only' and window['win32_error']==0 and window['rollback_error']==0,window
            assert window['state']==('disabled' if case=='relaunch' else 'not_windowed' if case=='restore-display' else 'applied'),window
            if window['state']=='applied':
                assert window['after']['client_x']==window['after']['client_y']==0,window
                assert window['before']['client_y']>0,window
                assert all(window['after'][k]==window['before'][k] for k in ('width','height')),window
            config=report['process']['display_config'];assert config['ok'] and config['policy']==request.get('display_profile','preserve'),config
            assert config['rollback_error']==0,config
            expected={'launch':1280,'relaunch':1024,'windowed-existing':1280,'restore-display':640}
            assert config['values']['0001']['value']==expected[case],config
            assert config['values']['0034']['value']==(0 if case=='restore-display' else 1),config
            if case=='launch':
                assert config['values']['0001']['previous_value']==640 and config['values']['0034']['previous_value']==0,config
                assert config['backup_ready'] and all(v['changed'] for v in config['values'].values()),config
        elif case.startswith('window-'):
            observed=report['process']['observation'];before=json.loads(frozen)['observation']
            assert {k:v for k,v in observed.items() if k!='elapsed_ms'}=={k:v for k,v in before.items() if k!='elapsed_ms'},'startup observation changed after completion'
            assert observed['last_sample_elapsed_ms']<=report['process']['observation']['elapsed_ms']
            if case=='window-stop':
                assert state['phase']=='stopped' and report['status']=='stopped',report
            elif case=='window-crash':
                assert p.returncode!=0 and state['phase']=='error' and report['process']['child_exit']==0xc0000094,report
                assert any(r.get('code')==0xc0000094 and r['event']=='exception_raised' and r.get('process_id')==observed['child_pid'] for r in report['startup_diagnostics']['records']),report
            else:
                assert p.returncode==0 and state['phase']=='completed' and report['process']['child_exit']==0,report
                assert observed['elapsed_ms']-observed['last_sample_elapsed_ms']>=7000,observed
            print('PASS: completed startup observer stays idle; supervision '+case,flush=True)
        elif case in ('version-repair','version-preserved'):
            assert p.returncode==0 and state['phase']=='completed' and report['process']['child_exit']==0,report
            result=report['process']['version_config']
            assert result['state']==('restored_missing' if case=='version-repair' else 'existing_preserved'),result
            assert not result['win32_error'] and not result['rollback_error'],result
            if case=='version-repair':assert result['version']=='20260921_1',result
            assert (CLIENT/'FINAL FANTASY XI'/'patch.ver').read_bytes()==(SESSION/'version-fixture.bin').read_bytes()
        elif case=='exit-failure':
            assert p.returncode!=0 and state['phase']=='error' and report['process']['child_exit']==0xc0000135,report
        elif case=='startup-diagnostics':
            assert p.returncode==0 and report['status']=='exited',report
            records=report['startup_diagnostics']['records']
            assert any(r.get('category')=='dll_load' for r in records),records
            assert any(r.get('module')=='FFXiMain.dll' and r.get('process_id')==report['process']['observation']['child_pid'] for r in records),records
            assert any(r['source']=='dxvk' and r.get('category')=='d3d9' for r in records),records
        elif case=='startup-exception':
            assert p.returncode!=0 and report['process']['child_exit']==0xc0000094,report
            assert any(r.get('code')==0xc0000094 and r['event']=='exception_raised' and r.get('process_id')==report['process']['observation']['child_pid'] for r in report['startup_diagnostics']['records']),report
        elif case in ('stop','trace-stop'):
            assert state['phase']=='stopped' and report['status']=='stopped',report
            if case=='trace-stop':assert any(r.get('event')=='game_start_enter' for r in report['startup_diagnostics']['records']),report
        elif case in STARTUP:
            rows=[r for r in report['startup_diagnostics']['records'] if r.get('source')=='startup']
            if case=='trace-off':
                assert not rows and 'startup_trace' not in report,report
                assert report['failure_reason']=='closed_before_game_window',report
            else:
                assert any(r['event']=='loader_import_hooks' and r['detail']>0 for r in rows),report
                assert all(r['process_id']==report['process']['observation']['child_pid'] for r in rows),report
                assert any(r['event']=='ffxi_com_return' and r['code']==0 and r['detail']==1 for r in rows),report
                assert any(r['event']=='game_start_enter' for r in rows),report
                assert not any(r['event']=='observer_failed' for r in rows),report
                if case=='trace-exception':
                    assert report['process']['child_exit']==0xc0000094,report
                    assert not any(r['event']=='game_start_return' for r in rows),report
                else:
                    assert any(r['event']=='game_start_return' and r['code']==STARTUP[case][1] for r in rows),report
                    expected_failure='game_main_failed' if case in ('trace-inner','trace-data') else 'game_start_returned_without_window'
                    assert report['process']['child_exit']==0 and report['failure_reason']==expected_failure,report
            if case!='trace-exception':
                fixture=json.loads((SESSION/'startup-fixture.json').read_text())
                assert fixture['hresult']==STARTUP[case][1],fixture
                if case!='trace-inner':assert fixture['last_error']==1234,fixture
            if case=='trace-data':
                assert any(r['event']=='game_main_return' and r['code']==0x88770000 for r in rows),report
                assert any(r['event']=='main_file_open' and r['code']==2 and r['detail']>>24==2 for r in rows),report
                assert any(r['event']=='main_file_read' and r['code']==0 and r['detail']==(1<<24|5) for r in rows),report
                assert any(r['event']=='main_file_size' and r['code']==0 and r['detail']==(1<<24|5) for r in rows),report
                assert any(r['event']=='main_directplay_load' and r['code']==0 and r['detail']==1 for r in rows),report
                assert any(r['event']=='main_windows_version' and r['code']==0 for r in rows),report
                assert report['client_data']['patch.ver']=={'state':'readable','bytes':5},report
                assert report['client_data']['FTABLE.DAT']['state']=='missing',report
            if case=='trace-inner':assert any(r['event']=='game_main_return' and r['code']==0x8007000e for r in rows),report
        elif case in PROFILE:
            check_profile(case,request,report)
            assert report['process']['child_exit']==0 and report['failure_reason']==('game_start_returned_without_window' if PROFILE[case] else 'closed_before_game_window'),report
        elif case=='rate-crash':check_crash(case,request,report,state)
        elif case in RATE:
            check_rate(case,request,report)
            assert p.returncode==0 and state['phase']=='completed' and report['process']['observation']['ffxi_window_seen'],report
        elif case=='missing-dependency':
            assert p.returncode!=0 and state['phase']=='error' and report['status']=='failed',report
            missing=[d for d in report['dependencies']['dependencies'] if not d['ok']]
            assert any(d['name'].lower()=='lsb-missing-fixture.dll' and d['win32_error']==126 for d in missing),missing
            assert not (SESSION/'login-fixture.json').exists(),'loader executed before dependency check passed'
        elif case in REJECTIONS:
            assert p.returncode!=0 and state['phase']=='error' and report['status']=='failed',report
            assert report['failure_reason']==REJECTIONS[case][1],report
            assert report['termination_reason']=='launcher_reported_failure',report
            assert state['error']==report['message'] and report['launch_stage']=='launch_failed',report
            assert report['events']==[REJECTIONS[case][1]],report
            if case=='reject-zero-exit':assert report['process']['child_exit']==0,report
        elif case in POST_LOGIN:
            assert p.returncode!=0 and state['phase']=='error' and report['status']=='failed',report
            assert report['failure_reason']==POST_LOGIN[case][1],report
            assert 'login_message_seen' in report['events'],report
            assert report['process']['child_exit']==0,report
            assert not report['process']['observation']['ffxi_window_seen'],report
        else:
            assert p.returncode==0 and report['status']=='ready' and not (SESSION/'login-fixture.json').exists(),report
        if case in ('launch','relaunch','exit-failure'):
            assert json.loads((SESSION/'login-fixture.json').read_text())['arguments_and_cwd_match']
        assert case in PROFILE or RATE.get(case,(0,False))[1] or 'frame_profile' not in report,report
        assert case in RATE or 'frame_rate' not in report,report
        assert not (SESSION/'display.sock').exists()
        assert hashlib.sha256(loader.read_bytes()).hexdigest()==manifest['key_files'][manifest['loader']]
        assert not list(loader.parent.glob('lsb-startup-*.exe')),'temporary diagnostic copy was not removed'
        if case not in ('missing-dependency','check-only'):
            check_cores(case,request,report)
            diagnostics=report['startup_diagnostics']
            assert diagnostics['policy']=='fixed_metadata_only' and len(diagnostics['records'])<=64,diagnostics
        for path in [*LOGS.glob('*'),*SESSION.glob('*.json')]:
            if path.is_file():
                data=path.read_bytes()
                assert b'LSB_private_account' not in data and b'quoted' not in data and 'quoted'.encode('utf-16le') not in data,path
        (LOGS/('launch-'+case+'.json')).write_text(json.dumps(report,indent=2))
        print('PASS: client launch',case,'literal argv/cwd, private diagnostics, receipt and shutdown',flush=True)


if __name__=='__main__':main()
