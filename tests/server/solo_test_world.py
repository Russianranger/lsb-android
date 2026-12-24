"""Write a ready-made world for trying content that the owner's character has not unlocked.

  python3 solo_test_world.py ENGINE BUILD OUTPUT.sql.gz

ENGINE is a source tree with the test engine (xi_test) and its database in the usual
XI_NETWORK_SQL_* variables. BUILD is a finished Step 2 of this release, or a patched
source tree standing in for one. The supervisor makes a fresh world from it in /state, so
this needs a disposable container. The result is an ordinary full database backup for
Build → Step 3. It holds one test account and no game files.

LSB_TEST_WORLD_DATABASE may name an empty database that the same user can fill. The
finished file is then imported there, and the engine signs in as every character and uses
its entrance.
"""
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import solo_upgrade_rehearsal as rehearsal

ACCOUNT, PASSWORD = 'tester', 'lsbtest1'
TABLES = ('chars', 'char_equip', 'char_exp', 'char_flags', 'char_history', 'char_inventory', 'char_jobs', 'char_look', 'char_merit', 'char_pet', 'char_points',
          'char_profile', 'char_skills', 'char_spells', 'char_stats', 'char_storage', 'char_unlocks', 'char_vars', 'handheld_squad_mates', 'handheld_squad_jobs')
JOBS = ('war', 'mnk', 'whm', 'blm', 'rdm', 'thf', 'pld', 'drk', 'bst', 'brd', 'rng', 'sam', 'nin', 'drg', 'smn', 'blu', 'cor', 'pup', 'dnc', 'sch')


def collect(engine):
    """Let the real engine build each character and copy its rows while it waits."""
    env = os.environ
    connection = ['-h', env['XI_NETWORK_SQL_HOST'], '-P', env['XI_NETWORK_SQL_PORT'], '-u', env['XI_NETWORK_SQL_LOGIN'], '-p' + env['XI_NETWORK_SQL_PASSWORD']]
    characters, dumps = [], []
    spec = engine / 'scripts/tests/systems/solo_test_world.lua'
    with tempfile.TemporaryDirectory(prefix='lsb-test-world-') as folder:
        folder = Path(folder)
        shutil.copyfile(Path(__file__).with_suffix('.lua'), spec)
        log = folder / 'engine.log'
        with log.open('w') as output:
            process = subprocess.Popen(['./xi_test', '--file', 'solo_test_world', '--verbose'], cwd=engine, env=dict(env, HH_WORLD=str(folder)), stdout=output, stderr=subprocess.STDOUT)
            try:
                while process.poll() is None:
                    if not (folder / 'ready').is_file():
                        time.sleep(.1)
                        continue
                    name, number, zone, x, y, z, rotation = (folder / 'ready').read_text().split('\t')
                    characters.append(dict(name=name, id=int(number), zone=int(zone), x=float(x), y=float(y), z=float(z), rotation=int(rotation)))
                    dumps.append(subprocess.run(['mariadb-dump', *connection, '--no-create-info', '--skip-triggers', '--skip-add-locks', '--skip-disable-keys', '--complete-insert', '--replace',
                                                 '--hex-blob', '--compact', '--where=charid=' + number, env['XI_NETWORK_SQL_DATABASE'], *TABLES], capture_output=True, text=True, check=True).stdout)
                    (folder / 'ready').unlink()
                    (folder / 'copied').touch()
            finally:
                process.kill() if process.poll() is None else None
                spec.unlink()
        assert process.returncode == 0 and len(characters) == 6, log.read_text(errors='replace')[-4000:]
    return characters, dumps


def statements(number, character, dump, account):
    """One character with a small number of its own, and everything the engine does not save by itself."""
    yield 'SET FOREIGN_KEY_CHECKS=0;'
    yield dump
    for table in TABLES:
        yield f"UPDATE {table} SET charid={number} WHERE charid={character['id']};"
    yield (f"UPDATE chars SET accid={account},charname='{character['name']}',gmlevel=5,pos_zone={character['zone']},pos_prevzone={character['zone']},"
           f"pos_x={character['x']},pos_y={character['y']},pos_z={character['z']},pos_rot={character['rotation']} WHERE charid={number};")
    yield f"UPDATE char_jobs SET unlocked=8388607,genkai=75,{','.join(f'{job}=75' for job in JOBS)} WHERE charid={number};"
    yield f"UPDATE char_stats SET hp=3000,mp=3000 WHERE charid={number};"
    yield f"UPDATE char_inventory SET quantity=1000000 WHERE charid={number} AND location=0 AND slot=0;"
    yield 'SET FOREIGN_KEY_CHECKS=1;'


def check(engine, output, database):
    """Import the finished file and play each character up to its entrance."""
    env = dict(os.environ, XI_NETWORK_SQL_DATABASE=database, PYTHONDONTWRITEBYTECODE='1')
    client = ['mariadb', '-h', env['XI_NETWORK_SQL_HOST'], '-P', env['XI_NETWORK_SQL_PORT'], '-u', env['XI_NETWORK_SQL_LOGIN'], '-p' + env['XI_NETWORK_SQL_PASSWORD'], database]
    with gzip.open(output, 'rt') as source:
        # The launcher's own import gives the triggers to its private database user in the same way.
        text = re.sub(r'/\*!50017 DEFINER=`[^`]*`@`[^`]*`\*/', '', source.read())
    subprocess.run(client, input=text, text=True, check=True)
    # One account holds one session, and the engine keeps every test character signed in.
    subprocess.run(client, input='UPDATE chars SET accid=accid+charid;', text=True, check=True)
    spec = engine / 'scripts/tests/systems/solo_test_world_check.lua'
    shutil.copyfile(Path(__file__).with_name('solo_test_world_check.lua'), spec)
    try:
        result = subprocess.run(['./xi_test', '--file', 'solo_test_world_check', '--verbose'], cwd=engine, env=env, capture_output=True, text=True, errors='replace', timeout=600)
    finally:
        spec.unlink()
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


def main(engine, build, output):
    tools = rehearsal.NEW_TOOLS
    characters, dumps = collect(Path(engine).resolve())
    rehearsal.deploy(tools, rehearsal.Build(build), 'fresh', '0000-test-world')
    rehearsal.act(tools, 'create-account', payload=f'LSBACCOUNT1\n{ACCOUNT}\n{PASSWORD}\n')
    account = rehearsal.sql(tools, f"SELECT id FROM accounts WHERE login='{ACCOUNT}';").strip()
    for number, (character, dump) in enumerate(zip(characters, dumps), 1):
        rehearsal.sql(tools, '\n'.join(statements(number, character, dump, int(account))))
    found = rehearsal.sql(tools, 'SELECT c.charname,c.pos_zone,(SELECT COUNT(*) FROM handheld_squad_mates m WHERE m.charid=c.charid),(SELECT COUNT(*) FROM char_inventory i WHERE i.charid=c.charid) FROM chars c ORDER BY charid;')
    print(found, end='')
    assert len(found.splitlines()) == 6 and all(line.split('\t')[2] == '6' for line in found.splitlines()), found
    rehearsal.act(tools, 'backup')
    with (rehearsal.STATE / 'export.sql').open('rb') as source, gzip.open(output, 'wb', 9) as target:
        shutil.copyfileobj(source, target)
    database = os.environ.get('LSB_TEST_WORLD_DATABASE')
    if database:
        check(Path(engine).resolve(), output, database)
        print('Every character signs in and passes its entrance')
    print(json.dumps(dict(output=str(output), bytes=Path(output).stat().st_size, account=ACCOUNT, characters=[character['name'] for character in characters])))


if __name__ == '__main__':
    main(*sys.argv[1:4])
