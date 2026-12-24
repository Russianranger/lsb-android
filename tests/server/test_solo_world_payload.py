"""The solo payload's own bookkeeping: managed files, saved rules and database steps."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from solo_mariadb_fixture import MariaDBFixture

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'server'))
import solo_world
from solo_world import migrations, rules

MODULES = ROOT / 'server/solo_world/modules'
SQL = [MODULES / name for name in ('handheld_squad/sql/handheld_squad.sql', 'handheld_squad/sql/handheld_squad_plans.sql', 'handheld_pit/sql/handheld_pit.sql')]


class ManagedFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / 'modules').mkdir()
        (self.root / 'modules/init.txt').write_text('# modules\ncustom/mine.lua')
        (self.root / 'modules/module_utils.lua').write_text('')

    def install(self):
        with patch.object(solo_world, 'apply_patches'), patch.object(solo_world.settings, 'apply'):
            solo_world.install(self.root)

    def contents(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}

    def test_every_module_is_registered_once_and_the_players_own_stays(self):
        self.install()
        first = self.contents()
        self.install()
        self.assertEqual(self.contents(), first)
        lines = (self.root / 'modules/init.txt').read_text().splitlines()
        self.assertEqual(lines, ['# modules', 'custom/mine.lua', 'handheld_solo', 'handheld_squad', 'handheld_pit'])
        self.assertIn('modules/handheld_pit/species.txt', first)
        self.assertFalse([name for name in first if '__pycache__' in name])

    def test_files_of_an_earlier_release_are_replaced_and_retired(self):
        import hashlib
        self.install()
        expected = self.contents()
        changed = self.root / 'modules/handheld_squad/lua/guilds.lua'
        retired = self.root / 'modules/handheld_solo/old_feature.lua'
        changed.write_text('-- the 0.8.8 version\n')
        retired.write_text('-- no longer needed\n')
        known = {key: [hashlib.sha256(path.read_bytes()).hexdigest()] for key, path in
                 (('handheld_squad/lua/guilds.lua', changed), ('handheld_solo/old_feature.lua', retired))}
        with patch.object(solo_world, 'PREVIOUS_MODULE_FILES', known):
            self.install()
        self.assertEqual(self.contents(), expected)

    def test_an_edited_or_additional_file_stops_before_anything_changes(self):
        self.install()
        for name, text in (('modules/handheld_solo/signet.lua', '-- mine\n'), ('modules/handheld_pit/lua/extra.lua', '-- mine\n')):
            with self.subTest(name):
                path = self.root / name
                original = path.read_bytes() if path.is_file() else None
                path.write_text(text)
                before = self.contents()
                with self.assertRaisesRegex(ValueError, 'Conflicting files in modules/'):
                    self.install()
                self.assertEqual(self.contents(), before)
                path.unlink() if original is None else path.write_bytes(original)

    def test_windows_line_endings_are_not_an_edit(self):
        self.install()
        expected = self.contents()
        for path in (self.root / 'modules/handheld_squad/lua').glob('*.lua'):
            path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
        self.install()
        self.assertEqual(self.contents(), expected)

    def test_an_unsuitable_source_is_refused(self):
        (self.root / 'modules/init.txt').unlink()
        with self.assertRaisesRegex(ValueError, 'does not support the handheld world modules'):
            self.install()


class RuleTests(unittest.TestCase):
    def test_the_launcher_and_the_map_share_every_default(self):
        catalogue = json.loads((MODULES / 'handheld_solo/rules.json').read_text())['rules']
        text = (MODULES / 'handheld_solo/rules.lua').read_text()
        block = re.search(r'local defaults =\n\{(.*?)\n\}', text, re.S)[1]
        lua = {name: int(value) for name, value in re.findall(r'(\w+) = (\d+)', block)}
        self.assertEqual(lua, {rule['id']: rule['default'] for rule in catalogue})
        for rule in catalogue:
            with self.subTest(rule['id']):
                self.assertIn(rule['default'], rules.allowed(rule))
                self.assertIn(rule['effect'], ('now', 'next', 'recall', 'restart', 'market'))
                self.assertLessEqual(len(rule['help']), 260)

    def test_only_listed_values_are_accepted(self):
        self.assertEqual(rules.check({'nm_respawn': 50}), {'nm_respawn': 50})
        for wrong in ({}, None, {'nm_respawn': 51}, {'nm_respawn': True}, {'nm_respawn': '50'}, {'unknown': 1}, {'pankration': 2}):
            with self.subTest(str(wrong)), self.assertRaises(ValueError):
                rules.check(wrong)

    def test_saved_rules_follow_their_world_and_ignore_damage(self):
        with MariaDBFixture() as db:
            db.run('CREATE TABLE server_variables (name VARCHAR(50) PRIMARY KEY, value INT, expiry INT UNSIGNED DEFAULT 0) ENGINE=InnoDB;')
            defaults = rules.load(db.run)
            rules.save(db.run, {'nm_respawn': 25, 'pankration': 0})
            rules.save(db.run, {'nm_respawn': 50})
            self.assertEqual(rules.load(db.run), dict(defaults, nm_respawn=50, pankration=0))
            db.run("UPDATE server_variables SET value=999 WHERE name='[HHRule]nm_respawn';")
            self.assertEqual(rules.load(db.run)['nm_respawn'], 100)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.source = tempfile.TemporaryDirectory()
        self.addCleanup(self.source.cleanup)
        self.root = Path(self.source.name)
        for path in SQL:
            target = self.root / 'modules' / path.relative_to(MODULES)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(path.read_text())

    def world(self):
        db = MariaDBFixture()
        db.__enter__()
        self.addCleanup(db.__exit__, None, None, None)
        db.run("CREATE TABLE chars (charid INT UNSIGNED PRIMARY KEY, name VARCHAR(15)) ENGINE=InnoDB; INSERT INTO chars VALUES (4,'Existing');")
        return db

    def test_steps_run_once_and_keep_what_is_there(self):
        db = self.world()
        # A world from 0.8.8 has the squad tables and no ledger.
        db.run(SQL[0].read_text())
        db.run("INSERT INTO handheld_squad_mates (charid,slot,name,main_job) VALUES (4,1,'June',3);")
        self.assertFalse(migrations.saved_schema_ready(db.run))
        self.assertEqual(migrations.migrate(self.root, db.run), ['0001-squad-base', '0002-squad-plans', '0003-pankration'])
        self.assertTrue(migrations.saved_schema_ready(db.run))
        db.run("INSERT INTO handheld_pit_records (charid,ladder,beaten) VALUES (4,1,3);")
        self.assertEqual(migrations.migrate(self.root, db.run), [])
        self.assertEqual(db.run('SELECT name FROM handheld_squad_mates;').strip(), 'June')
        self.assertEqual(db.run('SELECT beaten FROM handheld_pit_records;').strip(), '3')
        # Deleting the character deletes everything that belongs to it.
        db.run('DELETE FROM chars WHERE charid=4;')
        for table in migrations.COLUMNS:
            self.assertEqual(db.run(f'SELECT COUNT(*) FROM {table};').strip(), '0', table)

    def test_a_step_that_stopped_halfway_is_finished_later(self):
        db = self.world()
        complete = SQL[2].read_text()
        broken = self.root / 'modules/handheld_pit/sql/handheld_pit.sql'
        broken.write_text(complete.split(';', 2)[0] + '; CREATE TABLE broken (')
        with self.assertRaises(Exception):
            migrations.migrate(self.root, db.run)
        self.assertEqual(migrations.applied(db.run), {'0001-squad-base', '0002-squad-plans'})
        self.assertFalse(migrations.saved_schema_ready(db.run))
        broken.write_text(complete)
        self.assertEqual(migrations.migrate(self.root, db.run), ['0003-pankration'])

    def test_a_foreign_table_with_a_managed_name_is_refused(self):
        for statement, reason in (
                ('CREATE TABLE handheld_pit_records (charid INT UNSIGNED NOT NULL, ladder TINYINT UNSIGNED NOT NULL, PRIMARY KEY (charid,ladder)) ENGINE=InnoDB;', 'is missing beaten, draws, losses, wins'),
                ('CREATE TABLE handheld_pit_services (charid INT UNSIGNED NOT NULL, name VARCHAR(16), value INT UNSIGNED, PRIMARY KEY (charid)) ENGINE=InnoDB;', 'unexpected primary key'),
                ('CREATE TABLE handheld_pit_weeks (charid INT UNSIGNED NOT NULL, week INT UNSIGNED NOT NULL, matches INT, points INT, place INT, PRIMARY KEY (charid,week)) ENGINE=MyISAM;', 'must use InnoDB')):
            with self.subTest(reason):
                db = self.world()
                db.run(statement)
                with self.assertRaisesRegex(ValueError, reason):
                    migrations.migrate(self.root, db.run)

    def test_one_open_match_per_character(self):
        db = self.world()
        migrations.migrate(self.root, db.run)
        booking = "INSERT IGNORE INTO handheld_pit_matches (charid,ladder,cage,trainer,monster,own_level,foe_level) VALUES (4,1,1,1,UNHEX(REPEAT('00',24)),5,5);"
        db.run(booking)
        db.run(booking)
        self.assertEqual(db.run('SELECT COUNT(*) FROM handheld_pit_matches;').strip(), '1')
        db.run("UPDATE handheld_pit_matches SET state='void',live=NULL;")
        db.run(booking)
        db.run("UPDATE handheld_pit_matches SET state='paid',live=NULL WHERE live=1;")
        self.assertEqual(db.run('SELECT COUNT(*) FROM handheld_pit_matches WHERE live IS NULL;').strip(), '2')


if __name__ == '__main__':
    unittest.main()
