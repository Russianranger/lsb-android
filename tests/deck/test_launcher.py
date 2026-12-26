"""The Deck launcher's own logic. Needs the runtime's Cairo, so it runs in the package's sandbox:

    lsb shell launcher python3 -m unittest discover -s <this folder>
"""
import gzip
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for place in (HERE.parents[1] / 'deck', Path('/opt/lsb-deck/deck')):
    if (place / 'launcher').is_dir():
        sys.path.insert(0, str(place))
        break
sys.path.insert(0, str(HERE))

from launcher import android, game, mailbox, maps, pace, panels, store, support, ui, update, world  # noqa: E402
from launcher.draw import Canvas, PanelTheme, Theme, shorten, text_width, wrap  # noqa: E402


def program(machine=0x14c):
    """The smallest file that looks like a 32-bit Windows program."""
    data = bytearray(256)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 60, 64)
    data[64:68] = b'PE\0\0'
    struct.pack_into('<H', data, 68, machine)
    struct.pack_into('<H', data, 88, 0x10b)
    return bytes(data)


def installation(root):
    pol, ffxi = root / 'PlayOnlineViewer', root / 'FINAL FANTASY XI'
    for folder in (pol / 'viewer/com', ffxi / 'ROM/0', ffxi / 'ToolsUS'):
        folder.mkdir(parents=True)
    for path in (pol / 'pol.exe', pol / 'xiloader.exe', pol / 'viewer/com/polcore.dll', ffxi / 'FFXi.dll', ffxi / 'FFXiMain.dll'):
        path.write_bytes(program())
    (ffxi / 'ROM/0/0.DAT').write_bytes(b'x' * 100)
    return pol, ffxi


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)


class GameFiles(Folder):
    def test_a_complete_installation_is_described(self):
        installation(self.root)
        facts = game.inspect(self.root)
        self.assertEqual((facts['region'], facts['pol'], facts['game'], facts['loader']), ('US', 'PlayOnlineViewer', 'FINAL FANTASY XI', 'PlayOnlineViewer/xiloader.exe'))
        self.assertEqual(facts['core'], 'PlayOnlineViewer/viewer/com/polcore.dll')
        self.assertEqual(set(facts['key_files']), {facts['core'], 'FINAL FANTASY XI/FFXi.dll', 'FINAL FANTASY XI/FFXiMain.dll', facts['loader'], 'PlayOnlineViewer/pol.exe'})
        self.assertEqual(facts['files'], 6)

    def test_the_european_viewer_decides_the_region(self):
        pol, _ = installation(self.root)
        (pol / 'viewer/com/polcore.dll').rename(pol / 'viewer/com/polcoreeu.dll')
        self.assertEqual(game.inspect(self.root)['region'], 'EU')

    def test_the_copy_in_the_patch_cache_is_left_alone(self):
        pol, _ = installation(self.root)
        (pol / 'data/patchfiles').mkdir(parents=True)
        (pol / 'data/patchfiles/polcore.dll').write_bytes(program())
        self.assertEqual(game.inspect(self.root)['core'], 'PlayOnlineViewer/viewer/com/polcore.dll')

    def test_what_is_wrong_is_said(self):
        pol, ffxi = installation(self.root)
        (ffxi / 'FFXiMain.dll').write_bytes(program(0x8664))
        with self.assertRaisesRegex(ValueError, 'FFXiMain.dll is not a 32-bit'):
            game.inspect(self.root)
        (ffxi / 'FFXiMain.dll').write_bytes(program())
        (self.root / 'copy').mkdir()
        (self.root / 'copy/FFXiMain.dll').write_bytes(program())
        with self.assertRaisesRegex(ValueError, 'found 2'):
            game.inspect(self.root)
        (self.root / 'copy/FFXiMain.dll').unlink()
        (ffxi / 'ROM/0/0.DAT').unlink()
        (ffxi / 'ROM/0').rmdir()
        with self.assertRaisesRegex(ValueError, 'ROM folder'):
            game.inspect(self.root)
        (ffxi / 'ROM/0').mkdir()
        (self.root / 'link').symlink_to('/etc')
        with self.assertRaisesRegex(ValueError, 'contains a link'):
            game.inspect(self.root)

    def test_settings_for_the_game_are_the_ones_its_supervisor_takes(self):
        sys.path.insert(0, str(next(place for place in (HERE.parents[1] / 'runtime', Path('/opt/lsb-deck/runtime')) if place.is_dir())))
        import game_settings
        for controller in ('xbox', 'japanese', 'own'):
            for chord in ('rb', 'view+menu'):
                for menu in ('', 'large'):
                    values = game.game_settings({**store.DEFAULTS, 'controller': controller, 'chord': chord, 'menu_size': menu})
                    game_settings.validate(values)
                    self.assertEqual('padsin000' in values, controller != 'own')
                    if controller != 'own':   # RB takes screenshots, unless it opens the panels
                        self.assertEqual(values['padsin000'].split(',')[25], '-1' if chord == 'rb' else '11')
                        self.assertEqual(values['padmode000'].split(',')[4], '0', 'the game must not listen while a panel has the focus')
        text = game_settings.registry_file('US', values)
        self.assertIn('[HKEY_LOCAL_MACHINE\\Software\\WOW6432Node\\PlayOnlineUS\\SquareEnix\\FinalFantasyXI]\r\n', text)
        for wrong in ({}, {'0001': 1280}, {'0007': '1'}, {'0007': True}, {'padmode000': '1,1'}, {'padsin000': '1;2'}, {'0007': 1, 'x"\r\n[HKEY': 1}):
            with self.assertRaises(ValueError):
                game_settings.validate(wrong)


    def test_why_the_game_did_not_start(self):
        (self.root / 'logs').mkdir()
        record = self.root / 'logs/client-launch.json'
        job = mock.Mock(session='now', log=lambda lines: 'last lines of the log')
        help_ = '. Help → “Save a report” has the details.'
        with mock.patch.object(store, 'GAME', self.root):
            for result, status, expected in (
                    (dict(session_id='now', status='failed', failure_reason='server_rejected', message='The server returned a login error. Check the server log for its reason; export Diagnostics.'), {}, 'The server returned a login error. Check the server log for its reason'),
                    (dict(session_id='now', status='failed', events=['login_message_seen'], message='Waiting for the game display.'), dict(error='Client launch failed (Windows exit 5, error 0). Export Diagnostics.'), 'The sign-in worked, but the game closed again. Client launch failed (Windows exit 5, error 0)'),
                    (dict(session_id='before', status='failed', failure_reason='x', message='An old story.'), dict(error='No Vulkan device was found; export Diagnostics'), 'No Vulkan device was found'),
                    ({}, {}, 'last lines of the log')):
                store.write(record, result)
                job.status.return_value = status
                self.assertEqual(game.failure(job), expected + help_)


class AndroidBackup(Folder):
    def setUp(self):
        super().setUp()
        import stand_in
        self.client = self.root / 'client'
        installation(self.client)
        (self.client / 'FINAL FANTASY XI/USER').mkdir()
        (self.client / 'FINAL FANTASY XI/USER/mcr0.dat').write_bytes(b'macros')
        (self.root / 'world.sql').write_text('CREATE TABLE `accounts` (id int);\n')
        for name in ('navmeshes-aa', 'ximeshes-bb', 'navmeshes-old'):
            (self.root / 'maps' / name).mkdir(parents=True)
            (self.root / 'maps' / name / 'zone.nav').write_bytes(name.encode())
        self.archive = self.root / 'backup.zip'
        stand_in.backup(self.client, self.root / 'world.sql', self.archive, self.root / 'maps')

    def test_the_game_and_the_world_arrive_and_the_rest_stays_behind(self):
        seen = []
        receipt = android.extract(self.archive, self.root / 'out', lambda text, fraction: seen.append((text, fraction)))
        self.assertEqual((self.root / 'out/client/FINAL FANTASY XI/USER/mcr0.dat').read_bytes(), b'macros')
        self.assertEqual((self.root / 'out/world.sql').read_bytes(), (self.root / 'world.sql').read_bytes())
        self.assertEqual(sorted(path.name for path in (self.root / 'out').iterdir()), ['client', 'import.json', 'world.sql'])
        self.assertEqual(receipt['client']['region'], 'US')
        self.assertGreater(seen[-1][1], .9)
        self.assertLessEqual(max(fraction for _, fraction in seen), 1)
        self.assertEqual({text for text, _ in seen}, {'Checking the backup', 'Copying the game files and the world'})

    def test_the_map_files_that_this_version_needs_come_along(self):
        android.extract(self.archive, self.root / 'out', maps=['navmeshes-aa', 'ximeshes-bb'])
        self.assertEqual(sorted(path.relative_to(self.root / 'out/mesh-cache').as_posix() for path in (self.root / 'out/mesh-cache').rglob('*.nav')), ['navmeshes-aa/zone.nav', 'ximeshes-bb/zone.nav'])
        self.assertEqual((self.root / 'out/mesh-cache/ximeshes-bb/zone.nav').read_bytes(), b'ximeshes-bb')

    def test_only_the_world_when_asked(self):
        android.extract(self.archive, self.root / 'out', game_files=False)
        self.assertEqual(sorted(path.name for path in (self.root / 'out').iterdir()), ['import.json', 'world.sql'])

    def test_a_damaged_backup_leaves_nothing(self):
        import zipfile
        with zipfile.ZipFile(self.archive) as source:
            parts = {name: bytearray(source.read(name)) for name in source.namelist()}
        parts[android.DATA][len(parts[android.DATA]) // 2] ^= 1
        with zipfile.ZipFile(self.archive, 'w') as target:
            for name, data in parts.items():
                target.writestr(name, bytes(data))
        with self.assertRaises(ValueError):
            android.extract(self.archive, self.root / 'out')
        self.assertFalse((self.root / 'out').exists())

    def test_stopping_leaves_nothing(self):
        def stop(text, fraction):
            if text.startswith('Copying'):
                raise InterruptedError
        with self.assertRaises(InterruptedError):
            android.extract(self.archive, self.root / 'out', stop)
        self.assertFalse((self.root / 'out').exists())


class Versions(Folder):
    LIST = 'lsb-deck 1\nruntime runtime-a {0} 200 870 runtime-a.tar.zst\nwine wine-b {0} 70 700 wine-b.tar.xz\nworld world-c {0} 60 280 world-c.tar.zst\napp 0.10.0-deck.12 {0} 5 20 lsb.tar.zst\n'.format('0' * 64)

    def test_only_a_newer_version_is_offered_with_the_size_of_what_is_missing(self):
        release = self.root / 'components.txt'
        release.write_text(self.LIST)
        with mock.patch.object(update, 'RELEASE', 'file://' + str(self.root)), mock.patch.object(update, 'installed', return_value={'runtime-a', 'wine-b'}):
            self.assertEqual(update.look('0.10.0-deck.9'), dict(version='0.10.0-deck.12', bytes=65))
            self.assertEqual(update.look('0.9.1-deck.40')['version'], '0.10.0-deck.12')
            self.assertIsNone(update.look('0.10.0-deck.12'))
            self.assertIsNone(update.look('0.10.1-deck.1'))
            release.write_text('lsb-deck 2\n')
            with self.assertRaisesRegex(ValueError, 'newer installer'):
                update.look('0.10.0-deck.9')
            release.unlink()
            with self.assertRaisesRegex(ValueError, 'online'):
                update.look('0.10.0-deck.9')


class Files(Folder):
    def test_a_file_with_two_names_takes_space_once(self):
        (self.root / 'cache').mkdir()
        (self.root / 'world').mkdir()
        (self.root / 'cache/zone.nav').write_bytes(b'x' * 1000)
        (self.root / 'cache/zone2.nav').write_bytes(b'x' * 10)
        (self.root / 'world/zone.nav').hardlink_to(self.root / 'cache/zone.nav')
        seen = set()
        self.assertEqual((store.folder_size(self.root / 'world', seen), store.folder_size(self.root / 'cache', seen)), (1000, 10))
        self.assertEqual(store.folder_size(self.root), 1010)

    def test_the_work_of_the_server_tools_in_plain_words(self):
        for phase, message, expected in (('preparing_meshes', 'Downloading navmeshes: 100 MiB', ('Downloading the map files, 104 MB so far', None)),
                                         ('preparing_meshes', 'Downloading navmeshes: 100 MiB / 200 MiB', ('Downloading the map files, 104 MB so far', .5)),
                                         ('preparing_meshes', 'Extracting InoUno/ximeshes: 5 MiB checked', ('Unpacking the map files, 5 MB so far', None)),
                                         ('compressing', 'Compressing database checkpoint · 16 / 64 MiB', ('Packing the backup', .25)),
                                         ('building_database', 'Importing the selected database into an isolated generation…', ('Bringing your world in', None)),
                                         ('something_new', 'As it says', ('As it says', None)), (None, None, ('Working…', None))):
            self.assertEqual(world.say(dict(phase=phase, message=message)), expected)

    def test_settings_survive_unknown_and_damaged_content(self):
        with mock.patch.object(store.Settings, 'path', self.root / 'settings.json'):
            settings = store.Settings()
            settings['frame_rate'] = '60'
            self.assertEqual((self.root / 'settings.json').stat().st_mode & 0o777, 0o600)
            self.assertEqual(store.Settings()['frame_rate'], '60')
            (self.root / 'settings.json').write_text(json.dumps(dict(frame_rate=60, future=True, fps=True)))
            again = store.Settings()
            self.assertEqual((again['frame_rate'], again['fps']), (store.DEFAULTS['frame_rate'], True))
            (self.root / 'settings.json').write_text('{')
            self.assertEqual(store.Settings().values, store.DEFAULTS)
            with self.assertRaises(KeyError):
                settings['unknown'] = 1

    def test_a_world_file_is_unpacked_and_recognised(self):
        dump = b'-- MariaDB dump\n' + b'x' * 3000000 + b'\nCREATE TABLE `accounts` (\n'
        for name, data in (('plain.sql', dump), ('packed.sql.gz', gzip.compress(dump))):
            (self.root / name).write_bytes(data)
            support.unpack_sql(self.root / name, self.root / 'import.sql', lambda text, fraction: None)
            self.assertEqual((self.root / 'import.sql').read_bytes(), dump)
        (self.root / 'other.sql').write_bytes(b'CREATE TABLE `photos` (')
        (self.root / 'cut.sql.gz').write_bytes(gzip.compress(dump)[:-20])
        for name, problem in (('other.sql', 'not a database of a world'), ('cut.sql.gz', 'damaged')):
            with self.assertRaisesRegex(ValueError, problem):
                support.unpack_sql(self.root / name, self.root / 'import.sql', lambda text, fraction: None)
        self.assertEqual((self.root / 'import.sql').read_bytes(), dump, 'a wrong file must not replace a good one')
        self.assertFalse(list(self.root.glob('*.part')))

    def test_a_report_holds_no_password(self):
        for folder in ('launcher/logs', 'world/logs', 'world/run', 'world/state', 'game/logs', 'game/session'):
            (self.root / folder).mkdir(parents=True)
        (self.root / 'launcher/logs/launcher.log').write_text('typed hunter2 here')
        (self.root / 'world/run/update-credentials.json').write_text('hunter2')
        (self.root / 'world/run/root.cnf').write_text('password=database')
        app = mock.Mock(version='1', settings=mock.Mock(values={**store.DEFAULTS, 'account': 'me', 'password': 'hunter2'}, __getitem__=lambda self, key: self.values[key]))
        import zipfile
        with mock.patch.multiple(store, DATA=self.root, WORLD=self.root / 'world', GAME=self.root / 'game', LAUNCHER=self.root / 'launcher', STATE=self.root / 'world/state'):
            name = Path(support.report(app, lambda text, fraction: None)).name
        with zipfile.ZipFile(self.root / 'reports' / name) as archive:
            everything = b''.join(archive.read(entry) for entry in archive.namelist())
            self.assertIn('launcher/launcher.log', archive.namelist())
        self.assertNotIn(b'hunter2', everything)
        self.assertNotIn(b'database', everything)

    def test_the_mailbox_answers_only_its_own_launch(self):
        with mock.patch.object(mailbox, 'FOLDER', self.root):
            box = mailbox.Mailbox('me')
            box.begin()
            with self.assertRaisesRegex(RuntimeError, 'does not offer'):
                box.request('list', '', {})
            store.write(self.root / 'capability.json', dict(protocol=1, pid=5, companion=1, features=dict(guilds=1)))
            self.assertEqual(box.features(), dict(guilds=1))
            import threading

            def world_side():
                while not (self.root / 'request.json').exists():
                    time.sleep(.01)
                asked = json.loads((self.root / 'request.json').read_text())
                store.write(self.root / 'response.json', dict(id='other', session=asked['session'], ok=True, context='c', message='wrong'))
                time.sleep(.1)
                store.write(self.root / 'response.json', dict(id=asked['id'], session=asked['session'], ok=True, context='c', message=asked['action']))
            threading.Thread(target=world_side, daemon=True).start()
            self.assertEqual(box.request('guilds', '', {})['message'], 'guilds')
            other = mailbox.Mailbox('me')
            other.begin()
            with self.assertRaisesRegex(RuntimeError, 'no longer linked'):
                box.request('list', '', {})
            box.close()
            self.assertTrue((self.root / 'session.json').exists(), 'an older launch must not end a newer one')
            other.close()
            self.assertFalse((self.root / 'session.json').exists())

    def test_the_frame_rate_file(self):
        file = self.root / 'frame-rate.bin'
        with mock.patch.object(pace, 'FILE', file):
            self.assertFalse(pace.choose('60'))
            data = bytearray(pace.SIZE)
            struct.pack_into('<I', data, pace.MODE, 2)
            struct.pack_into('<I', data, pace.STATE, pace.PACING)
            struct.pack_into('<I', data, pace.TARGET, 1)
            struct.pack_into('<I', data, pace.WINDOWS, 1)
            struct.pack_into('<3HB', data, pace.WINDOW, 1000, 430, 1700, 60)
            file.write_bytes(data)
            self.assertEqual(pace.current(pace.read()), 'auto')
            self.assertEqual(pace.describe(pace.read()), '60 FPS now, with 4.3 ms of work per frame.')
            self.assertTrue(pace.choose('30'))
            self.assertEqual(pace.current(pace.read()), '30')


class Ground(unittest.TestCase):
    @staticmethod
    def mesh(levels):
        """One navigation tile with a flat square for each height."""
        vertices, polygons = [], []
        for level in levels:
            start = len(vertices)
            vertices += [(0, level, 0), (300, level, 0), (300, level, 300), (0, level, 300)]
            polygons.append(struct.pack('<4x6H6HHBB', start, start + 1, start + 2, start + 3, 0, 0, 0, 0, 0, 0, 0, 0, 1, 4, 0))
        body = b''.join(struct.pack('<3f', *vertex) for vertex in vertices) + b''.join(polygons)
        header = bytearray(100)
        struct.pack_into('<II', header, 0, 0x444e4156, 7)
        struct.pack_into('<II', header, 24, len(polygons), len(vertices))
        struct.pack_into('<6f', header, 72, 0, min(levels), 0, 300, max(levels), 300)
        return struct.pack('<III', 0x4d534554, 1, 1) + bytes(28) + struct.pack('<II', 1, 100 + len(body)) + header + body

    def zone(self, levels):
        with tempfile.NamedTemporaryFile(suffix='.nav') as file:
            file.write(self.mesh(levels))
            file.flush()
            return maps.Zone(file.name)

    def test_floors_are_numbered_from_the_top_and_do_not_flicker(self):
        zone = self.zone([0, 12, 30])
        self.assertEqual(zone.floors.count(), 3)
        self.assertEqual([round(height) for height in zone.floors.heights], [30, 12, 0])
        self.assertEqual([zone.floors.at(150, 150, level) for level in (31, 11, -1)], [0, 1, 2])
        self.assertEqual(zone.floors.at(150, 150, 60), -1)
        self.assertEqual(zone.floors.follow(1, 150, 150, 14), 1)
        self.assertEqual(zone.floors.follow(1, 150, 150, 29), 0)
        self.assertEqual(zone.floors.follow(1, 150, 150, 90), 1, 'in the air, the last floor stays')
        zone.draw(1)

    def test_a_flat_zone_has_one_floor(self):
        self.assertEqual(self.zone([0]).floors.count(), 1)

    def test_damaged_files_are_refused(self):
        whole = self.mesh([0])
        for data in (whole[:-4], b'XXXX' + whole[4:], whole + b'more', b''):
            with tempfile.NamedTemporaryFile() as file, self.assertRaises((ValueError, struct.error)):
                file.write(data)
                file.flush()
                maps.Zone(file.name)


class Window:
    """Stands in for SDL's window and events."""
    def __init__(self):
        self.shown = True

    def size(self):
        return 1280, 800

    def show_picture(self, picture):
        self.picture = picture

    def show(self):
        self.shown = True

    def hide(self):
        self.shown = False


class FakeSDL:
    queue = []

    def window(self, *args, **options):
        return Window()

    def events(self, timeout, nap=0):
        found, FakeSDL.queue = FakeSDL.queue, []
        return found


class Interface(unittest.TestCase):
    def setUp(self):
        FakeSDL.queue = []
        patch = mock.patch.object(ui.sdl, 'SDL', FakeSDL)
        patch.start()
        self.addCleanup(patch.stop)

    def app(self, screen, theme=Theme, answers=()):
        class App(ui.App):
            mailbox = World(dict(answers))
            closed = 0

            def close_panels(self):
                self.closed += 1

            def press_in_game(self, *keys):
                pass
        app = App('test', [('One', 'play', lambda: screen), ('Two', 'world', ui.Screen)], theme)
        app.draw()
        return app

    @staticmethod
    def press(app, *buttons):
        for button in buttons:
            FakeSDL.queue += [('pad', button), ('pad-up', button)]
            app.step(0)
            app.draw()

    def test_the_controller_reaches_everything(self):
        done = []

        class Page(ui.Screen):
            value = 'b'

            def build(self, rows):
                rows.row(ui.Button('one', 'One', lambda: done.append('one')), ui.Button('two', 'Two', lambda: done.append('two')))
                rows.choice('choice', 'Choice', [('a', 'A'), ('b', 'B'), ('c', 'C')], self.value, lambda value: setattr(self, 'value', value))
                for index in range(20):
                    rows.button(f'row{index}', f'Row {index}', lambda index=index: done.append(index))
        page = Page()
        app = self.app(page)
        self.press(app, 'right', 'a', 'left', 'a')
        self.assertEqual(done, ['two', 'one'])
        self.press(app, 'down', 'right')
        self.assertEqual(page.value, 'c')
        self.press(app, 'right', 'left', 'left', 'left')
        self.assertEqual(page.value, 'a')
        self.press(app, *['down'] * 20, 'a')
        self.assertEqual(done[-1], 19)
        self.assertGreater(page.scroll, 0)
        _, _, y, _, h = app.rects['row19']
        self.assertLessEqual(y + h, app.view[1], 'the focused row can be seen')
        self.press(app, 'b')
        self.assertTrue(app.rail_focus)
        self.press(app, 'down')
        self.assertEqual(app.tab, 1)
        self.press(app, 'lb')
        self.assertEqual(app.tab, 0)

    def test_holding_a_direction_repeats(self):
        class Page(ui.Screen):
            def build(self, rows):
                for index in range(9):
                    rows.button(f'row{index}', 'Row', None)
        page = Page()
        app = self.app(page)
        FakeSDL.queue = [('axis', 'ly', .9)]
        app.step(0)
        first = page.focus
        end = time.monotonic() + .75
        while time.monotonic() < end:
            app.step(0)
            time.sleep(.01)
        FakeSDL.queue = [('axis', 'ly', 0.0)]
        app.step(0)
        stopped = page.focus
        time.sleep(.2)
        app.step(0)
        self.assertEqual(first, 'row1')
        self.assertGreater(int(stopped[3:]), 2)
        self.assertEqual(page.focus, stopped)

    def test_typing_with_the_controller_and_with_keys(self):
        result = []
        app = self.app(ui.Screen())
        app.push(ui.Keyboard('Name', '', result.append, limit=6, allowed=str.isalpha))
        app.draw()
        self.press(app, 'a', 'right', 'a', 'l3', 'a', 'x', 'down', 'a')   # q w W, erase, S
        FakeSDL.queue = [('text', 'ab1é'), ('text', 'zz')]
        app.step(0)
        FakeSDL.queue = [('key', 13, 0, 0)]
        app.step(0)
        self.assertEqual(result, ['qwSabé'])
        self.assertEqual(len(app.stack), 1)

    def test_a_dialog_never_starts_on_what_loses_something(self):
        done = []
        app = self.app(ui.Screen())
        app.push(ui.Dialog('Sure?', 'It is gone then.', ('Delete', lambda: done.append('deleted'), 'danger'), ('Keep', lambda: done.append('kept'))))
        app.draw()
        self.press(app, 'a')
        self.assertEqual(done, ['kept'])

    def test_mouse_and_touch(self):
        done = []

        class Page(ui.Screen):
            def build(self, rows):
                for index in range(30):
                    rows.button(f'row{index}', 'Row', lambda index=index: done.append(index))
        page = Page()
        app = self.app(page)
        _, x, y, w, h = app.rects['row2']
        app.pointer(('press', 1, x + 5, y + 5))
        app.pointer(('release', 1, x + 5, y + 5))
        self.assertEqual(done, [2])
        app.pointer(('press', 1, x + 5, y + 5))
        app.pointer(('move', x + 5, y - 200))
        app.pointer(('release', 1, x + 5, y - 200))
        self.assertEqual(done, [2], 'dragging scrolls and does not press')
        self.assertGreater(page.scroll, 150)

    def test_work_reports_errors_and_can_be_stopped(self):
        ended = []
        app = self.app(ui.Screen())

        def work(task):
            while True:
                task.report('Working', .5)
                time.sleep(.005)
        task = app.start(work, ended.append)
        time.sleep(.05)
        self.assertEqual((task.text, task.fraction), ('Working', .5))
        task.cancelled = True
        task.thread.join(2)
        app.step(0)
        self.assertIsInstance(ended[0].error, InterruptedError)

    def test_text_fits(self):
        long = 'Donaudampfschifffahrtsgesellschaftskapitän ' * 3
        for line in wrap(long, 'body', 200):
            self.assertLessEqual(text_width(line, 'body'), 200)
        self.assertEqual(''.join(wrap(long, 'body', 200)).replace(' ', ''), long.replace(' ', ''))
        self.assertLessEqual(text_width(shorten(long, 'body', 200), 'body'), 200)
        Canvas(640, 400).text(0, 0, 'x')


ROSTER = dict(revision='r1', character=dict(id=1, name='Tester'), jobs=['WAR', 'WHM'], maxStartLevel=5, extended=True, tasks=[dict(task='Scouting', seconds=3600, rewards='Seals')], presets=[],
              slots=[dict(slot=1, name='Arya', mainJob='WAR', level=5, state='ready', xp=3, needed=500, levels='WAR 5', gear='Template'),
                     dict(slot=3, name='Bert', mainJob='WHM', level=7, state='active', xp=3, needed=500, levels='WHM 7', gear='Template')])


class World:
    """Answers like the map does."""
    def __init__(self, answers):
        self.asked, self.answers = [], answers

    def capability(self):
        return dict(protocol=1, pid=1, companion=1)

    def features(self):
        return dict.fromkeys(('presets', 'tactics', 'outfits', 'storage', 'guilds'), 1)

    def request(self, action, context, args, wanted=None):
        self.asked.append((action, context, args))
        return dict(ok=True, context='c1', message='', roster=json.loads(json.dumps(ROSTER)), **self.answers.get(action, {}))


class Companion(Interface):
    def open(self, page, **answers):
        app = self.app(page, PanelTheme, answers)
        self.settle(app)
        return app

    @staticmethod
    def settle(app):
        for _ in range(100):
            app.step(0)
            if not app.tasks:
                break
            time.sleep(.005)
        app.draw()

    def labels(self, app):
        return [cell.label for cell, *_ in app.rects.values()]

    def choose(self, app, label):
        app.screen.focus = next(key for key, (cell, *_) in app.rects.items() if cell.label == label)
        self.press(app, 'a')
        self.settle(app)

    def test_squadmates_are_called_on_exactly_the_shown_roster(self):
        page = panels.Squad()
        app = self.open(page)
        self.assertEqual(page.title, 'Tester  ·  2/6')
        self.assertEqual(self.labels(app), ['Create', 'Parties', 'Dismiss all', 'Refresh', '1  Arya', 'Summon', '3  Bert', 'Dismiss'])
        self.choose(app, 'Summon')
        self.assertEqual(app.mailbox.asked[-1], ('call', 'c1', dict(slot=1, revision='r1')))
        self.choose(app, '1  Arya')
        self.assertEqual(page.title, 'Arya  ·  WAR Lv. 5')
        self.choose(app, 'Start venture')
        self.choose(app, 'Scouting  ·  1 h')
        self.assertIsInstance(app.screen, ui.Dialog)
        self.choose(app, 'Send Arya')
        self.assertEqual(app.mailbox.asked[-1][2], dict(slot=1, task='Scouting', revision='r1'))
        self.press(app, 'b')
        self.assertEqual(page.title, 'Tester  ·  2/6')
        self.press(app, 'b')
        self.assertTrue(app.closed, 'back from the first page returns to the game')

    def test_a_new_squadmate(self):
        app = self.open(panels.Squad())
        self.choose(app, 'Create')
        self.choose(app, 'Name')
        FakeSDL.queue = [('text', 'cELIA')]
        app.step(0)
        app.screen.finish()
        app.draw()
        self.choose(app, 'Job')
        self.choose(app, 'WHM')
        self.choose(app, 'Create')
        self.assertEqual(app.mailbox.asked[-1], ('new', 'c1', dict(name='Celia', job='WHM', level=1, revision='r1')))

    def test_a_rule_keeps_what_still_fits_a_new_target(self):
        tactics = panels.Tactics(None, 1)
        tactics.words = dict(targets=[dict(id='party', title='party'), dict(id='enemy', title='enemy')],
                             conditions=[dict(id='hp_below', title='HP below', kind='percent', side='ally'), dict(id='always', title='always'), dict(id='tp', title='own TP', kind='tp')],
                             deeds=[dict(id='cure', title='cure', side='ally'), dict(id='provoke', title='provoke', side='enemy')])
        rule = dict(target='party', cond1='hp_below', arg1=50, cond2='tp', arg2=1000, action='cure', choice=0)
        self.assertEqual(tactics.describe(rule), 'party  ·  HP below 50% and own TP 1000  →  cure')
        tactics.retarget(rule, 'enemy')
        self.assertEqual((rule['cond1'], rule['arg1'], rule['cond2'], rule['arg2'], rule['action']), ('always', 0, 'tp', 1000, 'provoke'))

    def test_moving_a_part_of_a_stack(self):
        places = [dict(id=0, name='Inventory', used=2, capacity=30, open=True), dict(id=5, name='Satchel', used=0, capacity=30, open=True), dict(id=1, name='Safe', open=False, reason='Mog House')]
        item = dict(id=4096, slot=3, name='fire crystal', quantity=12, stamp='s')
        page = panels.Inventory()
        app = self.open(page, storage=dict(storage=dict(character='Tester', gil=1234567, containers=places, container=dict(id=0, open=True, items=[item]))),
                        storage_move=dict(changed=[dict(places[1], used=1)]))
        self.assertEqual(page.title, 'Tester  ·  1,234,567 gil')
        self.choose(app, 'Fire crystal  ×12')
        self.choose(app, 'Satchel')
        self.choose(app, 'Half')
        self.choose(app, '−1')
        self.choose(app, 'Move 5')
        self.assertEqual(app.mailbox.asked[-1], ('storage_move', 'c1', {'from': 0, 'slot': 3, 'item': 4096, 'stamp': 's', 'quantity': 5, 'to': 5}))
        self.assertEqual(page.place(5)['used'], 1)


class Dates(unittest.TestCase):
    def test_small_things(self):
        self.assertEqual([panels.span(seconds) for seconds in (0, 1, 60, 3599, 3600, 5400)], ['0 min', '1 min', '1 min', '1 h', '1 h', '1 h 30 min'])
        self.assertEqual([ui.size(count) for count in (0, 999, 1500, 2270857, 198824633, 17e9)], ['0 bytes', '999 bytes', '2 KB', '2.3 MB', '199 MB', '17.0 GB'])
        self.assertEqual(world.describe(dict(job=5, level=75, zone='Windurst Woods')), 'Level 75 RDM · Windurst Woods')
        self.assertEqual([world.zone(name) for name in ('Southern_San_dOria', 'RuLude_Gardens', 'Port_Jeuno')], ['Southern San d’Oria', 'Ru’Lude Gardens', 'Port Jeuno'])
        self.assertEqual(support.chord_buttons('view+menu'), {'view', 'menu'})


if __name__ == '__main__':
    unittest.main()
