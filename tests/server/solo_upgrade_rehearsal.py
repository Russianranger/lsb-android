"""Upgrade, play, restore and roll back a populated 0.8.8 solo world with the real tools of both releases.

  python3 solo_upgrade_rehearsal.py OLD_TOOLS OLD_BUILD NEW_BUILD SOURCE

OLD_TOOLS is the server folder of the 0.8.8 launcher and SOURCE the pinned server source.
OLD_BUILD and NEW_BUILD are the two releases' finished Step 2 results. Run it as root in a
disposable container only: the supervisor works in /state, /server-run and /server-logs, as
it does on the handheld, and every step goes through the supervisor's own actions.

A folder with a build receipt is used as it is (source_build_integration.py leaves both
there on ARM64). One without a receipt gets a substitute, and its programs are not
checked. Worlds are started only when their build contains the programs. Map files have
their own test, so the map may start without them.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time

STATE, RUN, LOGS = Path('/state'), Path('/server-run'), Path('/server-logs')
NEW_TOOLS = Path(__file__).resolve().parents[2] / 'server'
OWNER, SECOND, NEIGHBOUR = 21000, 21001, 21002
# The supplier's own price list belongs to a release, not to the players.
CATALOGUE = ('lsb_solo_auction_npc_prices', 'lsb_solo_auction_offers', 'lsb_solo_auction_revision')


# ---------------------------------------------------------------- inside the supervisor

def map_files(root, *args, **kwargs):
    """The map refuses to start without these folders. LSB_TEST_MESHES may name real ones."""
    for name in ('navmeshes', 'ximeshes'):
        folder = Path(root) / name
        if folder.is_dir() and any(folder.iterdir()):
            continue
        if folder.is_dir():
            folder.rmdir()
        if os.environ.get('LSB_TEST_MESHES'):
            folder.symlink_to(Path(os.environ['LSB_TEST_MESHES']) / name)
        else:
            folder.mkdir()
            (folder / 'placeholder.txt').write_text('No map files in this test')
    return {}


def leave_the_network():
    """Keep only this process tree's own loopback, as in airplane mode."""
    os.unshare(os.CLONE_NEWNET)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
        name = struct.pack('16sH14s', b'lo', 0, b'')
        flags = struct.unpack('16sH14s', fcntl.ioctl(control, 0x8913, name))[1]
        fcntl.ioctl(control, 0x8914, struct.pack('16sH14s', b'lo', flags | 1, b''))


def worker(tools, request):
    """Run one supervisor action with one release's tools in this process."""
    sys.path.insert(0, tools)
    sys.dont_write_bytecode = True
    import manager
    if request.pop('substitute', False):
        def identities(root, programs=None):
            files = {name: Path(root) / name for name in (manager.required_programs(root) if programs is None else programs)}
            return {name: dict(sha256=hashlib.sha256(path.read_bytes() if path.is_file() else b'absent').hexdigest()) for name, path in files.items()}
        manager.validate_binaries = lambda root, programs=None: None
        manager.validate_jemalloc = identities
    manager.prepare_meshes = map_files if request['action'] == 'start' else lambda *args, **kwargs: {}
    for folder in (STATE, RUN, LOGS):
        folder.mkdir(parents=True, exist_ok=True)
    (RUN / 'stop').unlink(missing_ok=True)
    action = request['action']
    if request.get('fault') == 'migration':
        from solo_world import migrations
        name, step = migrations.STEPS[-1]

        def broken(root, query):
            # MariaDB keeps the tables that were created before the failure.
            text = (Path(root) / 'modules/handheld_pit/sql/handheld_pit.sql').read_text()
            query(text.split(';', 1)[0] + ';')
            raise RuntimeError('Simulated storage failure')
        migrations.STEPS = migrations.STEPS[:-1] + ((name, broken),)
    if action == 'receipt':
        root = STATE / 'source-build/server'
        solo = 0
        if request['solo']:
            import solo_world
            solo = solo_world.FORMAT
        report = dict(state='passed', allocator='jemalloc', solo_world=solo, build_id=request['build_id'], binaries=manager.validate_jemalloc(root), source=manager.source_info(root),
                      selected_source=dict(origin='rehearsal'), content_sha256=manager.tree_fingerprint(root), content_fingerprint_version=manager.PAYLOAD_FINGERPRINT_VERSION)
        manager.atomic(root / 'android-build.json', report)
        return
    if action in ('sql', 'session'):
        generation = manager.current()
        meta = json.loads((generation / 'deployment.json').read_text())
        creds = manager.start_database(generation)
        try:
            if action == 'sql':
                print(manager.sql(request['text'], creds['game'], 'lsb', meta['database']), end='')
            else:
                if hasattr(manager, 'solo_session'):
                    world = manager.solo_session(generation, meta, creds)
                else:
                    from solo_world import WorldSession
                    world = WorldSession(lambda statement: manager.sql(statement, creds['game'], 'lsb', meta['database']))
                world.start()
                world.service()
                world.stop()
        finally:
            manager.stop_database(creds)
        return
    if action == 'start':
        try:
            leave_the_network()
            print('Started without a network')
        except PermissionError:
            print('This container cannot leave the network')
    (RUN / 'request.json').write_text(json.dumps(request))
    try:
        manager.main()
    finally:
        manager.stop_children()


# ---------------------------------------------------------------- the rehearsal

class Build:
    """A finished Step 2, or a patched source tree standing in for one."""
    def __init__(self, folder, solo=True):
        self.folder, self.solo = Path(folder), solo
        self.substitute = not (self.folder / 'android-build.json').is_file()
        self.programs = (self.folder / 'xi_map').is_file()


substitute = True


def act(tools, action, fails=None, kill_after=None, payload=None, **request):
    request.update(action=action, substitute=substitute)
    started = time.monotonic()
    process = subprocess.Popen([sys.executable, __file__, '--worker', str(tools), json.dumps(request)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', start_new_session=True)
    try:
        output, _ = process.communicate(payload or '', timeout=kill_after or 1800)
    except subprocess.TimeoutExpired:
        # Android ends the app and everything below it at once.
        os.killpg(process.pid, signal.SIGKILL)
        pid = RUN / 'mysql.pid'
        if pid.is_file():
            os.kill(int(pid.read_text()), signal.SIGKILL)
        process.wait()
        print(f'{action}: killed after {kill_after} s', flush=True)
        return None
    if fails is not None:
        assert process.returncode != 0 and fails in output, output[-3000:]
    else:
        assert process.returncode == 0, output[-4000:]
    print(f'{action}{" " + request["database_mode"] if "database_mode" in request else ""}: {"refused as expected" if fails else "ok"}, {time.monotonic() - started:.0f} s', flush=True)
    return output


def wait_for_ports():
    """0.8.8 does not start while finished connections of another test linger."""
    for port in (13306, 54231, 54230, 54001, 54002, 54003, 51220, 51240):
        for _ in range(90):
            with socket.socket() as probe:
                try:
                    probe.bind(('127.0.0.1', port))
                    break
                except OSError:
                    time.sleep(1)


def play(tools):
    """Start the active world, wait until it is ready and stop it, as the launcher does."""
    if tools != NEW_TOOLS:
        wait_for_ports()
    started = time.monotonic()
    (RUN / 'status.json').unlink(missing_ok=True)
    with (LOGS / 'rehearsal-play.log').open('w+') as output:
        process = subprocess.Popen([sys.executable, __file__, '--worker', str(tools), json.dumps(dict(action='start', substitute=substitute))],
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        ready = None
        while process.poll() is None and time.monotonic() - started < 1500:
            time.sleep(.5)
            try:
                phase = json.loads((RUN / 'status.json').read_text())['phase']
            except (OSError, ValueError, KeyError):
                continue
            if phase == 'running':
                ready = time.monotonic() - started
                time.sleep(2)
                (RUN / 'stop').touch()
                break
        code = process.wait(timeout=600)
        output.seek(0)
        text = output.read()
    maps = LOGS / 'xi_map.log'
    # A requested stop ends the action with this message. Anything else is a failure.
    stopped = code == 1 and text.rstrip().endswith('InterruptedError: Server operation stopped')
    assert ready is not None and stopped, text[-3000:] + (maps.read_text(errors='replace')[-3000:] if maps.is_file() else '')
    offline = ', without a network' if 'Started without a network' in text else ''
    print(f'play: ready after {ready:.0f} s, closed after {time.monotonic() - started:.0f} s{offline}', flush=True)


def sql(tools, text):
    return act(tools, 'sql', text=text)


def active():
    return json.loads((STATE / 'active.json').read_text())


def tables(tools):
    """Everything that belongs to players, their squads or the running world."""
    text = (STATE / 'generations' / active()['current'] / 'server/tools/dbtool.py').read_text()
    kept = text[text.index('player_data = ['):]
    kept = {line.strip().strip('",')[:-4] for line in kept[:kept.index(']')].splitlines()[1:] if '.sql' in line}
    present = set(sql(tools, 'SHOW TABLES;').split())
    return sorted(name for name in present if name in kept or name.startswith(('handheld_', 'lsb_solo_')))


def snapshot(tools):
    """One row count and digest per table. Every value is compared as its exact bytes."""
    names = tables(tools)
    columns = {name: [] for name in names}
    listing = "SELECT table_name,column_name FROM information_schema.columns WHERE table_schema=DATABASE() ORDER BY table_name,ordinal_position;"
    for line in sql(tools, listing).splitlines():
        name, column = line.split('\t')
        if name in columns:
            columns[name].append(f"IFNULL(HEX(CAST(`{column}` AS BINARY)),'~')")
    output = sql(tools, '\n'.join(f"SELECT '#{name}'; SELECT CONCAT_WS(',',{','.join(columns[name])}) FROM `{name}`;" for name in names))
    rows = {}
    for line in output.splitlines():
        if line.startswith('#'):
            current_rows = rows[line[1:]] = []
        else:
            current_rows.append(line)
    assert sorted(rows) == names
    return {name: (len(lines), hashlib.sha256('\n'.join(sorted(lines)).encode()).hexdigest()) for name, lines in rows.items()}


def same(before, after, ignore=()):
    changed = sorted(name for name in before if name not in ignore and before[name] != after.get(name))
    assert not changed, {name: (before[name], after.get(name)) for name in changed}


OLD_WORLD = f"""
INSERT INTO accounts (id,login,password) VALUES (1000,'returning','x'),(1001,'second','x');
INSERT INTO chars (charid,accid,charname,nation,pos_zone,gmlevel) VALUES ({OWNER},1000,'Returning',0,230,0),({SECOND},1000,'Alternate',1,234,0),({NEIGHBOUR},1001,'Neighbour',2,238,0);
INSERT INTO char_look (charid,face,race,size) VALUES ({OWNER},1,3,1),({SECOND},2,7,0),({NEIGHBOUR},3,8,2);
INSERT INTO char_stats (charid,mjob) VALUES ({OWNER},1),({SECOND},2),({NEIGHBOUR},3);
INSERT INTO char_flags (charid) VALUES ({OWNER}),({SECOND}),({NEIGHBOUR});
UPDATE char_jobs SET unlocked=2097151,war=75,whm=75,blm=40 WHERE charid={OWNER};
UPDATE char_exp SET war=43999,whm=1200 WHERE charid={OWNER};
UPDATE char_points SET sandoria_cp=123456,guild_smithing=40000,guild_cooking=1999,jetton=777 WHERE charid={OWNER};
REPLACE INTO char_skills (charid,skillid,value,`rank`) VALUES ({OWNER},48,600,6),({OWNER},49,1000,10);
REPLACE INTO char_vars (charid,varname,value,expiry) VALUES
 ({OWNER},'[GUILD]currentGuild',4,0),({OWNER},'[GUILD]daily_points',3200,0),({OWNER},'[BLUAF]PaymentDay',54321,0),({OWNER},'[CORAF]Timer',54322,0),
 ({OWNER},'HH_RECALL',213,0),({SECOND},'Quest[3][12]Prog',2,0);
INSERT INTO server_variables (name,value,expiry) VALUES ('[SPAWN]17408018',UNIX_TIMESTAMP()+90000,0),('[PH]King_Arthro',12,0),('[GUILD]pattern',5,0) ON DUPLICATE KEY UPDATE value=VALUES(value);
INSERT INTO handheld_squad_mates (charid,slot,name,main_job,sub_job,role) VALUES
 ({OWNER},1,'Mira',3,5,'healer'),({OWNER},2,'Tarn',1,0,'tank'),({OWNER},3,'Osk',2,0,'auto'),({OWNER},4,'Lune',4,0,'damage'),({OWNER},5,'Brio',10,0,'support'),({OWNER},6,'Ines',6,0,'auto'),({SECOND},1,'Mira',7,0,'auto');
INSERT INTO handheld_squad_jobs (charid,slot,job,total_xp) VALUES ({OWNER},1,3,921521),({OWNER},1,5,400000),({OWNER},2,1,1500),({OWNER},3,2,7),({OWNER},6,6,50),({SECOND},1,7,99);
INSERT INTO handheld_squad_gear (charid,slot,job,equip_slot,itemid) VALUES ({OWNER},1,3,4,12440),({OWNER},2,1,0,16535);
INSERT INTO handheld_squad_ventures (charid,slot,job,task,ready_at,xp,gil,itemid,quantity) VALUES ({OWNER},3,2,'caravan',UNIX_TIMESTAMP()-100,1800,600,736,1),({OWNER},6,6,'forage',UNIX_TIMESTAMP()+90000,300,0,833,2);
INSERT INTO auction_house (itemid,stack,seller,seller_name,date,price) VALUES (4096,0,{OWNER},'Returning',UNIX_TIMESTAMP()-3600,250),(833,0,{OWNER},'Returning',UNIX_TIMESTAMP()-3600,99999),(736,0,{NEIGHBOUR},'Neighbour',UNIX_TIMESTAMP()-60,88888);
INSERT INTO delivery_box (charid,charname,box,itemid,quantity,sender) VALUES ({OWNER},'Returning',1,65535,4321,'Neighbour'),({OWNER},'Returning',1,4096,12,'Neighbour');
INSERT INTO char_inventory (charid,location,slot,itemId,quantity,signature,extra) VALUES
 ({OWNER},0,1,12440,1,'',''),({OWNER},0,2,16535,1,'Returning',UNHEX('0102030405060708090A0B0C0D0E0F101112131415161718')),({OWNER},1,1,4096,99,'',''),({OWNER},4,5,13505,1,'',''),({SECOND},0,1,17440,1,'','');
REPLACE INTO char_equip (charid,slotid,equipslotid,containerid) VALUES ({OWNER},1,4,0),({OWNER},2,0,0);
"""

NEW_PROGRESS = f"""
INSERT INTO handheld_squad_presets (charid,preset,name) VALUES ({OWNER},1,'Evening');
INSERT INTO handheld_squad_preset_mates (charid,preset,position,slot,main_job,sub_job,role,use_gear,use_rules) VALUES ({OWNER},1,1,1,3,5,'healer',1,1);
INSERT INTO handheld_squad_rules (charid,slot,job,position,enabled,target,cond1,arg1,cond2,arg2,action,choice,cooldown,gear) VALUES ({OWNER},1,3,1,1,'self','hp_below',50,'',0,'spell','1',30,'');
INSERT INTO char_inventory (charid,location,slot,itemId,quantity,signature,extra) VALUES ({OWNER},0,3,2500,1,'',UNHEX('5892000C28998500000000000000000000000000000000AA'));
INSERT INTO handheld_pit_matches (charid,state,ladder,cage,trainer,monster,own_level,foe_level,outcome,exp,jettons) VALUES ({OWNER},'decided',1,1,1,UNHEX('5892000C28998500000000000000000000000000000000AA'),10,2,'win',5,5);
INSERT INTO handheld_pit_records (charid,ladder,beaten,wins) VALUES ({OWNER},1,1,1);
INSERT INTO handheld_pit_weeks (charid,week,matches,points) VALUES ({OWNER},2900,3,23);
INSERT INTO handheld_pit_rewards (charid,source,jettons) VALUES ({OWNER},'1.1',20);
INSERT INTO server_variables (name,value) VALUES ('[HHRule]nm_respawn',51);
UPDATE char_points SET jetton=1234 WHERE charid={OWNER};
"""


def publish(tools, build, build_id):
    """Put a finished build where Step 2 leaves it and return its identity."""
    global substitute
    substitute = build.substitute
    root = STATE / 'source-build/server'
    shutil.rmtree(root.parent, ignore_errors=True)
    shutil.copytree(build.folder, root, symlinks=True)
    if build.substitute:
        act(tools, 'receipt', solo=build.solo, build_id=build_id)
    return json.loads((root / 'android-build.json').read_text())['build_id']


def stage(tools, build, mode, build_id, **options):
    build_id = publish(tools, build, build_id)
    act(tools, 'stage-build', build_id=build_id, database_mode=mode, database='xidb', **options)
    generation = json.loads((STATE / 'staged.json').read_text())['generation']
    act(tools, 'check-staged', build_id=build_id, generation=generation)
    return dict(build_id=build_id, generation=generation)


def deploy(tools, build, mode, build_id, **options):
    staged = stage(tools, build, mode, build_id, **options)
    act(tools, 'deploy-staged', **staged)
    assert active()['current'] == staged['generation']


# A running world moves these on by itself.
RUNNING = ('auction_house', 'conquest_system', 'lsb_solo_conquest_clock', 'server_variables')


def main(old_tools, old_build, new_build, source):
    global substitute
    assert os.geteuid() == 0 and not (STATE / 'active.json').exists(), 'Use a disposable container without a world'
    old, new, plain = Build(old_build), Build(new_build), Build(source, solo=False)
    print('== a world from 0.8.8', flush=True)
    deploy(old_tools, old, 'fresh', '0000-old')
    sql(old_tools, OLD_WORLD)
    act(old_tools, 'session')
    if old.programs:
        play(old_tools)
    released = snapshot(old_tools)
    assert 'handheld_solo_schema' not in released

    print('== the new launcher keeps running that world', flush=True)
    act(NEW_TOOLS, 'session')
    if old.programs:
        play(NEW_TOOLS)
    before = snapshot(old_tools)
    assert sorted(before) == sorted(released), 'The new launcher changed the tables of an older world'
    same(released, before, ignore=RUNNING)
    assert before['chars'][0] == 3 and before['handheld_squad_mates'][0] == 7 and before['handheld_squad_ventures'][0] == 2
    oldest = active()['current']

    print('== a migration that fails halfway, and an update that is killed', flush=True)
    build_id = publish(NEW_TOOLS, new, '0001-new')
    act(NEW_TOOLS, 'stage-build', fails='Simulated storage failure', fault='migration', build_id=build_id, database_mode='copy-current')
    assert active()['current'] == oldest
    act(NEW_TOOLS, 'stage-build', kill_after=25, build_id=build_id, database_mode='copy-current')
    assert active()['current'] == oldest
    substitute = old.substitute
    same(before, snapshot(old_tools))

    print('== keep current player data', flush=True)
    deploy(NEW_TOOLS, new, 'copy-current', '0002-new')
    upgraded = active()['current']
    after = snapshot(NEW_TOOLS)
    same(before, after, ignore=CATALOGUE)
    assert all(before[name] != after[name] for name in CATALOGUE), 'The enlarged supply was not installed'
    added = sorted(set(after) - set(before))
    assert 'handheld_pit_matches' in added and 'handheld_squad_presets' in added, added

    print('== back to 0.8.8 and forward again', flush=True)
    act(NEW_TOOLS, 'rollback')
    assert active() == dict(current=oldest, previous=upgraded)
    same(before, snapshot(old_tools))
    if old.programs:
        play(NEW_TOOLS)
        same(before, snapshot(old_tools), ignore=RUNNING)
    act(NEW_TOOLS, 'rollback')
    same(after, snapshot(NEW_TOOLS))

    print('== services may run any number of times without paying twice', flush=True)
    act(NEW_TOOLS, 'session')
    if new.programs:
        play(NEW_TOOLS)
    once = snapshot(NEW_TOOLS)
    for _ in range(2):
        act(NEW_TOOLS, 'session')
    same(once, snapshot(NEW_TOOLS), ignore=RUNNING)

    print('== checkpoint and restore', flush=True)
    sql(NEW_TOOLS, NEW_PROGRESS)
    progress = snapshot(NEW_TOOLS)
    act(NEW_TOOLS, 'create-checkpoint')
    checkpoint = next(folder.name for folder in (STATE / 'checkpoints').iterdir())
    sql(NEW_TOOLS, f"DELETE FROM handheld_squad_mates WHERE charid={OWNER}; UPDATE char_points SET jetton=0; DELETE FROM handheld_pit_matches;")
    act(NEW_TOOLS, 'restore-checkpoint', checkpoint_id=checkpoint)
    same(progress, snapshot(NEW_TOOLS))

    print('== full export into a fresh import', flush=True)
    act(NEW_TOOLS, 'backup')
    shutil.copyfile(STATE / 'export.sql', STATE / 'import.sql')
    deploy(NEW_TOOLS, new, 'import', '0003-new')
    same(progress, snapshot(NEW_TOOLS), ignore=('handheld_solo_schema',))

    if new.programs:
        print('== playing after Step 3 makes its copy stale', flush=True)
        staged = stage(NEW_TOOLS, new, 'copy-current', '0007-new')
        play(NEW_TOOLS)
        act(NEW_TOOLS, 'deploy-staged', fails='Check the staged build and database before deploying', **staged)
        act(NEW_TOOLS, 'check-staged', fails='Stage its database again', **staged)

    print('== solo features off and on again', flush=True)
    kept = {name: value for name, value in snapshot(NEW_TOOLS).items() if name.startswith(('handheld_', 'char_', 'chars', 'accounts', 'delivery_box')) and name != 'handheld_solo_schema'}
    deploy(NEW_TOOLS, plain, 'copy-current', '0004-plain')
    if plain.programs:
        play(NEW_TOOLS)
    same(kept, snapshot(NEW_TOOLS))
    deploy(NEW_TOOLS, new, 'copy-current', '0005-new')
    same(kept, snapshot(NEW_TOOLS))

    print('== a fresh world', flush=True)
    deploy(NEW_TOOLS, new, 'fresh', '0006-new')
    fresh = snapshot(NEW_TOOLS)
    assert fresh['chars'][0] == 0 and fresh['handheld_pit_matches'][0] == 0 and fresh['handheld_solo_schema'][0] == 3, fresh
    act(NEW_TOOLS, 'session')
    print('Upgrade rehearsal passed', flush=True)


if __name__ == '__main__':
    if sys.argv[1] == '--worker':
        worker(sys.argv[2], json.loads(sys.argv[3]))
    else:
        main(Path(sys.argv[1]).resolve(), *sys.argv[2:5])
