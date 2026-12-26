"""The launcher's screens."""
import os
from pathlib import Path
import sys
import threading
import time

from . import android, game, host, pace, store, support, update, world
from .draw import PanelTheme
from .mailbox import Mailbox
from .maps import Map
from .panels import Actions, Guilds, Inventory, Squad
from .ui import App, Button, Dialog, Files, Keyboard, Screen, Text, size

HOME = Path(os.environ.get('LSB_USER_HOME', '/home'))
GAME_MODE = any(os.environ.get(name) for name in ('GAMESCOPE_WAYLAND_DISPLAY', 'SteamGamepadUI')) or os.environ.get('XDG_CURRENT_DESKTOP') == 'gamescope'


def when(stamp):
    """A date as people say it."""
    then, now = time.localtime(stamp), time.localtime()
    clock = time.strftime('%H:%M', then)
    days = (time.mktime(now[:3] + (12, 0, 0, 0, 0, -1)) - time.mktime(then[:3] + (12, 0, 0, 0, 0, -1))) / 86400
    if days < .5:
        return 'Today, ' + clock
    if days < 1.5:
        return 'Yesterday, ' + clock
    return time.strftime('%A, ' if days < 6 else '%d %B %Y, ', then) + clock


def many(count, thing):
    return f'{count} {thing}' + ('' if count == 1 else 's')


def places():
    """Where files may come from. SteamOS shows the same card under two paths, so each folder counts once."""
    found, seen = [], set()

    def add(name, path):
        try:
            real = path.resolve()
            if path.is_dir() and real not in seen:
                seen.add(real)
                found.append((name, str(path)))
        except OSError:   # a card that was just taken out
            pass
    add('Downloads', HOME / 'Downloads')
    add('Home folder', HOME)
    for base in (Path('/run/media/deck'), Path('/run/media'), Path('/mnt'), Path('/media')):
        try:
            entries = sorted(entry for entry in base.iterdir() if entry != Path('/run/media/deck') and any(entry.iterdir()))
        except OSError:
            continue
        for entry in entries:
            add(f'Card or drive “{entry.name}”', entry)
    add('LSB backups', store.BACKUPS)
    return found


class Work(Screen):
    """Something that takes a while: what happens now, how far it is, and a way to stop."""
    kicker, busy = 'PLEASE WAIT', True

    def __init__(self, title, work, done=None, note='', failed=None):
        super().__init__()
        self.title, self.work, self.done, self.note, self.failed, self.seen = title, work, done, note, failed, None

    def opened(self):
        self.task = self.app.start(self.work, self.ended)
        self.began = time.monotonic()

    def build(self, ui):
        ui.gap(40)
        ui.text(self.task.text or 'Getting ready…', 'big')
        ui.progress(self.task.fraction)
        seconds = int(time.monotonic() - self.began)
        ui.text(f'{seconds // 60}:{seconds % 60:02d}', 'small', 'muted')
        if self.note:
            ui.gap(10)
            ui.text(self.note, 'small', 'muted')
        ui.gap(24)
        ui.button('stop', 'Stopping…' if self.task.cancelled else 'Stop', self.stop, enabled=not self.task.cancelled)

    def stop(self):
        self.task.cancelled = True

    def back(self):
        self.app.push(Dialog('Stop this?', 'What is already there stays as it was before.', ('Stop', self.stop, 'danger'), ('Continue', None, 'primary')))

    def ended(self, task):
        while self.app.screen is not self and self in self.app.stack:
            self.app.pop(self.app.screen)
        if self in self.app.stack:
            self.app.pop(self)
        if task.error is None:
            if self.done:
                self.done(task.result)
        elif not isinstance(task.error, InterruptedError):
            (self.failed or (lambda error: self.app.alert('That did not work', str(error) or type(error).__name__)))(task.error)


# --- Play ----------------------------------------------------------------------------------------------------------
class Play(Screen):
    title = 'Play Final Fantasy XI'

    def poll(self):
        now = (world.status(), world.alive())
        changed, self.last = now != getattr(self, 'last', None), now
        return changed

    def build(self, ui):
        app, settings = self.app, self.app.settings
        if not (world.active() and game.prepared() and settings['account']):
            return self.setup(ui)
        status = world.status()
        phase = status.get('phase')
        state = {'running': 'Vana’diel is ready.', None: 'The world wakes up with the game, in about half a minute.', 'stopping': 'The world is being saved.'}.get(phase, 'The world is waking up. You need not wait for it.')
        ui.button('play', 'Play', self.play, state, icon='play', style='primary', height=118)
        character = next((c for player in world.players() if player['login'] == settings['account'] for c in player['characters']), None)
        ui.row(Button('person', character['name'] if character else settings['account'], lambda: app.push(Accounts()),
                      (world.describe(character) if character else 'No character yet') + '\nChange account', icon='person'),
               Button('state', 'Stop the world' if phase else 'Start the world', self.toggle, 'Saves everything first' if phase else 'Without the game', icon='world',
                      enabled=phase in (None, 'running')))
        if app.failure:
            ui.notice(app.failure, 'warning', 'alert')
        if world.update_available():
            ui.button('update-world', 'Update your world', self.update, 'This version of LSB brings a newer world. Your characters and rules move along, and the present world is kept.', icon='update')
        if not GAME_MODE and not store.read(store.LAUNCHER / 'steam.json').get('added'):
            ui.button('steam', 'Add LSB to Steam', app.add_to_steam, 'Then it is in your library in Game Mode, under Non-Steam.', icon='pad')
        if GAME_MODE:
            ui.text('In the game, press ' + support.chord_name(settings['chord']) + ' for squadmates, map, inventory and guilds.', 'small', 'muted')

    def setup(self, ui):
        """Three things are needed. Each can come from LSB Android in one go."""
        app = self.app
        has_world, has_files, has_windows, has_account = bool(world.active()), game.installed(), game.prepared(), bool(app.settings['account'])
        waiting = (store.STATE / 'import.sql').is_file()   # a move from LSB Android that was stopped halfway
        nothing = not has_world and not has_files and not waiting
        ui.text('LSB needs three things before the first start.' + (' A complete backup from LSB Android brings them all.' if nothing else ''), 'body', 'muted')
        if self.focus in [key for key, done in (('world', has_world), ('files', has_files), ('account', has_account), ('windows', has_windows)) if done]:
            self.focus = None   # what is done hands over to what comes next
        if nothing:
            ui.button('android', 'Bring everything from LSB Android', app.import_android, 'Your characters, world and game files, from “Export complete session backup” in the app.', icon='download', style='primary', height=96)
            ui.heading('Or step by step')
        elif waiting:
            ui.button('continue', 'Go on with your world from LSB Android', lambda: app.push(Work('Bringing everything from LSB Android', app.finish_move, app.moved_in)),
                      'The files are here. The world still has to be prepared.', icon='download', style='primary', height=96)
        step = lambda key, label, done, action, todo, ready, after=True: ui.button(key, label, action, ready if done else todo, icon='check' if done else 'next', enabled=after and not done,
                                                                                    style='selected' if done else 'normal')
        if not waiting or has_world:
            step('world', '1. The world', has_world, self.fresh, 'Create a new, empty world. The first time downloads about 350 MB of map files.', 'Ready')
        step('files', '2. The game files', has_files, app.choose_client, 'Choose a folder with an installed PlayOnline and Final Fantasy XI.', 'Ready')
        if has_files and not has_windows:
            ui.button('windows', 'Prepare the Windows environment', app.prepare_windows, 'Takes about a minute, once.', icon='game', style='primary')
        step('account', '3. Your account', has_account, lambda: app.push(Accounts()), 'Choose or create the account for your world.', app.settings['account'], has_world)

    def fresh(self):
        self.app.push(Work('Creating your world', lambda task: world.prepare(task.report, 'fresh'), lambda _: self.app.toast('Your world is ready'),
                           'The map files come from the places where LandSandBoat keeps them. This needs a connection once; later you can play offline.'))

    def update(self):
        self.app.push(Dialog('Update your world?', 'The world is copied and then updated. If anything goes wrong, the present one stays in use.',
                             ('Update', lambda: self.app.push(Work('Updating your world', self.app.updated_world, lambda _: self.app.toast('Your world is up to date'))), 'primary'), ('Not now', None)))

    def toggle(self):
        if world.alive():
            self.app.push(Work('Stopping the world', lambda task: world.stop(task.report)))
        else:
            self.app.push(Work('Starting the world', lambda task: world.wait_ready(task.report)))

    def play(self):
        self.app.play()


class Starting(Work):
    """From the Play button to the game's window."""
    def __init__(self):
        super().__init__('Starting Final Fantasy XI', self.launch, self.playing, failed=self.broken)

    def launch(self, task):
        world.wait_ready(task.report)
        task.report('Signing in', None)
        # The world ties this launch to the character that enters, so it has to know of it first.
        self.app.mailbox = Mailbox(self.app.settings['account'])
        self.app.mailbox.begin()
        self.job = job = game.launch(self.app.settings)
        while job.code() is None:
            status = job.status()
            if status.get('phase') == 'game_window_observed':
                return job
            try:
                task.report(*game.say(status))
            except InterruptedError:
                job.stop()
                while job.code() is None:
                    time.sleep(.1)
                raise
            time.sleep(.15)
        raise RuntimeError(game.failure(job))

    def playing(self, job):
        self.app.game_started(job)

    def broken(self, error):
        self.app.failure = str(error)


class Accounts(Screen):
    title, kicker = 'Your account', 'WORLD'

    def __init__(self):
        super().__init__()
        self.name = self.password = ''

    def build(self, ui):
        app = self.app
        ui.text('Accounts belong to the world on this device. They have nothing to do with your PlayOnline account.', 'small', 'muted')
        for player in world.players():
            names = ', '.join(c['name'] for c in player['characters']) or 'No characters'
            ui.button('account:' + player['login'], player['login'], lambda login=player['login']: self.choose(login), names, icon='person',
                      style='selected' if player['login'] == app.settings['account'] else 'normal')
        ui.heading('New account')
        ui.field('name', 'Name', self.name, self.set_name, limit=16, allowed=lambda c: ' ' < c <= '~', hint='Up to 16 characters')
        ui.field('password', 'Password', self.password, self.set_password, secret=True, limit=32, allowed=lambda c: ' ' <= c <= '~', hint='Up to 32 characters')
        ui.button('create', 'Create this account', self.create, enabled=bool(self.name and self.password), style='primary')

    def set_name(self, value):
        self.name = value

    def set_password(self, value):
        self.password = value

    def create(self):
        name, password = self.name, self.password
        self.offline('Creating the account', lambda task: world.account_request(task.report, 'create-account', name, password), lambda _: self.use(name, password))

    def offline(self, title, work, done):
        """The account table is only changed while the world is stopped."""
        def stopped(task):
            world.stop(task.report)
            return work(task)
        self.app.push(Work(title, stopped, done))

    def use(self, name, password):
        self.app.settings['account'], self.app.settings['password'] = name, password
        self.app.failure = ''
        self.app.toast(f'{name} signs in from now on')
        if len(self.app.stack) > 1:
            self.app.pop()

    def choose(self, login):
        self.app.push(Dialog(login, 'Its password is needed once. If you no longer know it, set a new one.',
                             ('Enter the password', lambda: self.ask('Password of ' + login, lambda password: self.use(login, password)), 'primary'),
                             ('Set a new password', lambda: self.ask('New password for ' + login, lambda password: self.offline(
                                 'Changing the password', lambda task: world.account_request(task.report, 'set-password', login, password), lambda _: self.use(login, password)))),
                             ('Cancel', None)))

    def ask(self, title, done):
        self.app.push(Keyboard(title, '', lambda value: done(value) if value else None, True, 32, lambda c: ' ' <= c <= '~'))


# --- World ---------------------------------------------------------------------------------------------------------
class World(Screen):
    title, kicker = 'World', 'YOUR VANA’DIEL'

    def poll(self):
        now = world.status()
        changed, self.last = now != getattr(self, 'last', None), now
        return changed

    def build(self, ui):
        record = world.active()
        if not record:
            ui.text('There is no world yet. The Play page sets it up.')
            return
        status = world.status()
        ui.text(status.get('message', 'The world is asleep. Nothing happens in it until you play.'), 'body', 'muted')
        rules = world.Rules()
        changed = rules.changed()
        ui.button('rules', 'Solo rules', lambda: self.app.push(Rules()), 'World defaults' if not changed else f'{changed} changed', icon='settings')
        ui.button('accounts', 'Accounts', lambda: self.app.push(Accounts()), f"{many(record.get('accounts', 0), 'account')}, {many(record.get('characters', 0), 'character')}", icon='person')
        ui.toggle('keep', 'Keep the world awake in the launcher', self.app.settings['keep_world'], lambda value: self.set('keep_world', value),
                  'The next start of the game takes seconds. It uses about 2.7 GB of memory until you leave LSB.')
        build = record.get('build', {})
        source = (record.get('selected_source') or {}).get('commit', '')[:10]
        ui.heading('About this world')
        ui.text(f"LandSandBoat {source or 'of unknown origin'} with solo features {build.get('solo_world', '–')}, for client {record.get('expected_client', '–')}. Only this device can reach it.", 'small', 'muted')
        ui.button('log', 'Look at the log', lambda: self.app.push(Log('World log', store.WORLD / 'logs')), icon='file')

    def set(self, key, value):
        self.app.settings[key] = value


class Rules(Screen):
    title, kicker = 'Solo rules', 'WORLD'

    def opened(self):
        self.rules = world.Rules()

    def poll(self):
        if self.rules.pending and world.alive():
            before = self.rules.applied
            self.rules = world.Rules()
            return self.rules.applied != before
        return False

    def build(self, ui):
        ui.text('They belong to this world and follow it into copies and backups.', 'small', 'muted')
        if self.rules.message:
            ui.notice(self.rules.message)
        group = ''
        for rule in self.rules.rules:
            if rule['group'] != group:
                group = rule['group']
                ui.heading(group)
            value, waiting = self.rules.value(rule), rule['id'] in self.rules.pending
            detail = rule['help'] + ' ' + self.rules.EFFECTS.get(rule.get('effect'), 'Takes effect when the world starts.')
            if waiting:
                detail += ' Saved, waiting for the world.'
            if rule['type'] == 'switch':
                ui.toggle(rule['id'], rule['title'], value == 1, lambda on, rule=rule: self.change(rule, int(on)), detail)
            else:
                ui.choice(rule['id'], rule['title'], [tuple(choice) for choice in rule['choices']], value, lambda new, rule=rule: self.change(rule, new), detail)

    def change(self, rule, value):
        self.rules.change(rule, value)


class Log(Screen):
    kicker, view_only = 'LOG', True

    def __init__(self, title, folder):
        super().__init__()
        self.title, self.folder, self.file = title, Path(folder), None

    def build(self, ui):
        if self.file is None:
            files = sorted((path for path in self.folder.glob('*') if path.is_file() and path.suffix in ('.log', '.json', '.txt')), key=lambda path: -path.stat().st_mtime)
            for path in files[:60]:
                ui.button('log:' + path.name, path.name, lambda path=path: self.open(path), icon='file', value=size(path.stat().st_size) + ' · ' + when(path.stat().st_mtime))
            if not files:
                ui.text('No logs yet.', 'body', 'muted')
            return
        for line in support.tail(self.file, 160):
            ui.row(Text(line or ' ', 'mono', 'muted'))

    def open(self, path):
        self.file, self.title, self.scroll = path, path.name, 0

    def back(self):
        if self.file is not None:
            self.file, self.scroll = None, 0
        else:
            super().back()


# --- Game ----------------------------------------------------------------------------------------------------------
class Game(Screen):
    title, kicker = 'Game', 'FINAL FANTASY XI'

    def build(self, ui):
        app, settings = self.app, self.app.settings
        put = lambda key: lambda value: settings.__setitem__(key, value)
        ui.text('Changes apply at the next start of the game.', 'small', 'muted')
        ui.choice('display', 'Picture', [('windowed800sharp', 'Sharp'), ('windowed800', 'Normal'), ('windowed720', '1280 × 720')], settings['display'], put('display'),
                  'Sharp draws the 3D picture at twice the size of the screen. Normal saves battery.')
        ui.choice('frame_rate', 'Frame rate', [('client', 'The game’s own'), ('auto', 'Automatic'), ('60', '60, steady'), ('30', '30, steady')], settings['frame_rate'], put('frame_rate'),
                  'The game’s own is 30. Automatic uses 60, goes to 30 where 60 cannot be held, and keeps the world at its real speed. It is new: if the game has trouble with it, go back to its own.'
                  + ('' if settings['frame_rate'] == 'client' else ' On a Deck with an OLED screen, also set the frame limit in the ··· menu to 60.'))
        ui.toggle('fps', 'Show the frame rate', settings['fps'], put('fps'))
        ui.choice('menu_size', 'Menus and text', [('', 'As the game has it'), ('small', 'Small'), ('medium', 'Medium'), ('large', 'Large')], settings['menu_size'], put('menu_size'))
        ui.toggle('audio', 'Sound', settings['audio'], put('audio'))
        ui.heading('Controller')
        ui.choice('controller', 'Buttons', [('xbox', 'A confirms'), ('japanese', 'B confirms'), ('own', 'My own')], settings['controller'], put('controller'),
                  'Written into the game when it starts. “My own” leaves what the game’s setup tool saved.')
        ui.toggle('rumble', 'Vibration', settings['rumble'], put('rumble'), enabled=settings['controller'] != 'own')
        ui.button('padtool', 'Open the game’s controller setup', self.configure, 'For a layout of your own. It is a small Windows program; the right trackpad moves the pointer.', icon='pad', enabled=game.prepared())
        ui.choice('chord', 'Companion panels', support.CHORDS, settings['chord'], put('chord'), 'Opens squadmates, map, inventory and guilds over the running game. F12 always works too.')
        ui.heading('Files')
        facts = game.record()
        if game.installed():
            ui.text(f"{facts.get('files', 0):,} files, {size(facts.get('bytes', 0))}, region {facts.get('region')}. Loader: {facts.get('loader')}", 'small', 'muted')
        ui.button('files', 'Replace the game files' if game.installed() else 'Choose the game files', app.choose_client, 'From a folder on this device, a card or a drive.', icon='folder')
        ui.button('windows', 'Prepare the Windows environment again', app.renew_windows, 'If the game no longer starts. Your game files and macros stay.', icon='game', enabled=game.installed())
        ui.heading('Compatibility')
        ui.choice('dxvk', 'Graphics translation', [('2.5.3', 'DXVK 2.5.3'), ('2.7.1', 'DXVK 2.7.1')], settings['dxvk'], put('dxvk'), 'Try the other one if the picture is wrong.')

    def configure(self):
        def work(task):
            job = game.configure_controller()
            job.wait(task.report, game.say)
        self.app.settings['controller'] = 'own'
        self.app.push(Work('Controller setup', work, note='The setup opens in its own window. Close it when you are done.'))


# --- Backups -------------------------------------------------------------------------------------------------------
class Backups(Screen):
    kicker = 'YOUR WORLD'
    title = 'Backups'

    def build(self, ui):
        settings, have = self.app.settings, bool(world.active())
        ui.text('A backup holds everything in your world: accounts, characters, squadmates, rules. The game files are not part of it.', 'small', 'muted')
        ui.button('save', 'Back up now', self.save, icon='download', style='primary', enabled=have, detail='The world stops for a moment.')
        ui.choice('days', 'Automatic backup', [(0, 'Never'), (1, 'Every day'), (3, 'Every three days'), (7, 'Every week')], settings['checkpoint_days'], lambda value: settings.__setitem__('checkpoint_days', value),
                  'When you leave LSB, at most once in this time.')
        ui.choice('keep', 'Keep', [(2, 'The newest 2'), (3, 'The newest 3'), (5, 'The newest 5'), (10, 'The newest 10')], settings['checkpoint_keep'], lambda value: settings.__setitem__('checkpoint_keep', value))
        ui.heading('On this device')
        points = world.checkpoints()
        for point in points:
            ui.button('point:' + point['checkpoint_id'], when(point['created_at']), lambda point=point: self.open(point), icon='backups',
                      detail=f"{many(point.get('characters', 0), 'character')} in {many(point.get('accounts', 0), 'account')}" + ('' if point['fits'] else ' · from an earlier version of the world'), value=size(point.get('bytes', 0)))
        if not points:
            ui.text('None yet.', 'body', 'muted')
        ui.heading('Move')
        ui.button('import', 'Bring a world into LSB', self.bring, 'From LSB Android or from a database file. Your present world is kept as the previous one.', icon='folder')

    def save(self):
        self.app.push(Work('Backing up your world', self.app.back_up, lambda _: self.app.toast('Backed up')))

    def open(self, point):
        buttons = [('Copy it to another place', lambda: self.export(point), 'primary')]
        if point['fits']:
            buttons.insert(0, ('Go back to this', lambda: self.restore(point), 'danger'))
        self.app.push(Dialog(when(point['created_at']), 'Going back replaces the present world with this one. What happened since then is gone from the world in use.'
                             if point['fits'] else 'This backup belongs to an earlier version of the world. Copy it to a file and bring that in to use it.', *buttons, ('Cancel', None)))

    def restore(self, point):
        def work(task):
            world.stop(task.report)
            world.restore_point(task.report, point['checkpoint_id'])
        self.app.push(Work('Going back', work, lambda _: self.app.toast('Your world is as it was then')))

    def export(self, point):
        def chosen(folder):
            self.app.pop()
            source = store.STATE / 'checkpoints' / point['checkpoint_id'] / 'database.sql.gz'
            target = Path(folder) / time.strftime('LSB-world-%Y-%m-%d-%H%M.sql.gz', time.localtime(point['created_at']))
            self.app.push(Work('Copying the backup', lambda task: support.copy(source, target, task.report), lambda _: self.app.alert('Copied', f'The backup is now in {target}')))
        self.app.push(Files('Where to?', places(), chosen, folders=True))

    def bring(self):
        def chosen(path):
            self.app.pop()
            if path.suffix == '.zip':
                return self.app.confirm_android(path, game_files=not game.installed())
            self.app.push(Dialog('Use this world?', f'{path.name} becomes your world. The present one is kept as the previous world.', ('Use it', lambda: self.app.push(
                Work('Bringing in the world', lambda task: self.app.bring_database(path, task), lambda _: self.app.toast('Your world has changed'))), 'primary'), ('Cancel', None)))
        self.app.push(Files('Choose a world', places(), chosen, lambda name: name.lower().endswith(('.sql', '.sql.gz', '.zip')), note='A complete backup from LSB Android (.zip) or a database file (.sql or .sql.gz)'))


# --- Settings and help ---------------------------------------------------------------------------------------------
class Settings(Screen):
    title, before = 'Settings', ''

    def opened(self):
        self.app.start(lambda task: update.previous(), lambda task: setattr(self, 'before', task.result or ''))

    def build(self, ui):
        app, settings = self.app, self.app.settings
        ui.toggle('autoplay', 'Start the game right away', settings['autoplay'], lambda value: settings.__setitem__('autoplay', value), 'LSB then opens with the game. Press Stop while it starts to come here instead.')
        ui.button('steam', 'Add LSB to Steam', app.add_to_steam, 'For Game Mode. Do this in Desktop Mode.', icon='pad', enabled=not GAME_MODE)
        ui.heading('Version')
        ui.button('update', 'Look for a new version', app.look_for_update, f'This is {app.version}.', icon='update')
        if self.before not in ('', 'none', 'no answer'):
            ui.button('previous', 'Go back to the version before', app.use_previous, self.before, icon='back')
        ui.heading('Space')
        ui.button('space', 'Show what takes space', lambda: app.push(Space()), f'{size(store.free_space())} free', icon='backups')


class Space(Screen):
    title, kicker, busy = 'Space', 'SETTINGS', True

    def opened(self):
        def measure(task):
            seen = set()
            return [(name, store.folder_size(path, seen)) for name, path in (('Game files', store.GAME / 'client'), ('Windows environment', store.GAME / 'prefix'),
                    ('Worlds', store.STATE / 'generations'), ('Map files for the next world', store.STATE / 'mesh-cache'), ('World backups', store.STATE / 'checkpoints'))]
        self.sizes = None
        self.app.start(measure, lambda task: setattr(self, 'sizes', task.result))

    def build(self, ui):
        if self.sizes is None:
            return ui.progress(None, 'Counting…')
        self.busy = False
        for name, count in self.sizes:
            if count > 1000000:   # map files that a world shares are counted there
                ui.row(Text(name, 'strong', weight=2), Text(size(count), 'body', 'accent', 'right'))
        previous = store.read(store.STATE / 'active.json').get('previous')
        if previous and (store.STATE / 'generations' / previous).is_dir():
            ui.gap()
            ui.button('previous', 'Remove the previous world', lambda: self.app.push(Dialog('Remove the previous world?', 'It was kept when your world was last updated or restored. The present world and your backups stay.',
                      ('Remove it', lambda: self.drop(previous), 'danger'), ('Keep it', None, 'primary'))), 'Kept from the last update or restore.')

    def drop(self, previous):
        def work(task):
            task.report('Removing the previous world', None)
            store.remove(store.STATE / 'generations' / previous)
        self.app.push(Work('Removing', work, lambda _: self.opened()))


class Help(Screen):
    title, kicker = 'Help', 'SUPPORT'

    def build(self, ui):
        app = self.app
        ui.button('report', 'Save a report', self.report, 'One file with logs and settings, for finding out what went wrong. No password, no game files.', icon='file', style='primary')
        ui.row(Button('launcher-log', 'Launcher logs', lambda: app.push(Log('Launcher logs', store.LAUNCHER / 'logs')), icon='file'),
               Button('world-log', 'World logs', lambda: app.push(Log('World logs', store.WORLD / 'logs')), icon='file'),
               Button('game-log', 'Game logs', lambda: app.push(Log('Game logs', store.GAME / 'logs')), icon='file'))
        ui.heading('Good to know')
        for line in ('Steam’s “Exit game” is safe. The world notices, saves and stops by itself.',
                     'The power button is safe too. The world sleeps with the Deck and goes on when it wakes.',
                     'STEAM + X opens Steam’s keyboard for chatting in the game.',
                     'A back button can open the companion panels: give it the key F12 in Steam’s controller settings.',
                     'LSB is one folder. Close it, move the folder to a card or another Deck, start it there and add it to Steam again.'):
            ui.text('·  ' + line, 'small', 'muted')
        ui.heading('About')
        ui.text(f'LSB {app.version}. World server by LandSandBoat. Final Fantasy XI belongs to Square Enix; its files are your own.', 'small', 'muted')

    def report(self):
        def done(path):
            self.app.alert('Report saved', f'It is in {path}')
        self.app.push(Work('Saving a report', lambda task: support.report(self.app, task.report), done))


# --- The application -----------------------------------------------------------------------------------------------
class Leave(Screen):
    title, kicker = 'Leave LSB', 'GOOD NIGHT, VANA’DIEL'

    def build(self, ui):
        ui.text('The world is saved and goes to sleep. Nothing runs in the background after that.', 'body', 'muted')
        ui.gap()
        ui.button('leave', 'Save and leave', self.app.leave, icon='moon', style='primary', height=96)


class Launcher(App):
    def __init__(self):
        self.settings = store.Settings()
        self.failure, self.job, self.leaving, self.played, self.ticks = '', None, False, False, 0
        self.mailbox, self.before, self.panel, self.down = None, None, 0, set()
        super().__init__('LSB', [('Play', 'play', Play), ('World', 'world', World), ('Game', 'game', Game), ('Backups', 'backups', Backups), ('Settings', 'settings', Settings), ('Help', 'tools', Help), ('Leave', 'moon', Leave)],
                         fullscreen=GAME_MODE)
        self.version = (store.APP / 'VERSION').read_text().strip()
        self.status = lambda: [world.summary(world.status())] if self.before is None else [('B: back to the game', 'muted')]
        self.pad_seen = GAME_MODE
        support.watch_hotkey(self)

    # Setup
    def import_android(self):
        def chosen(path):
            self.pop()
            self.confirm_android(path, True)
        self.push(Files('Choose the backup', places(), chosen, lambda name: name.lower().endswith('.zip'),
                        note='In LSB Android: Tools, Backup and recovery, “Export complete session backup”. Copy lsb-complete-session.zip to a card, a drive or this Deck.'))

    def confirm_android(self, path, game_files):
        text = 'Your characters and the world come along' + (', and so do the game files with your macros and settings.' if game_files else '. The game files on this Deck stay as they are.')
        self.push(Dialog('Use this backup?', text + '\nThis takes some minutes. The backup itself is not changed.',
                         ('Start', lambda: self.push(Work('Bringing everything from LSB Android', lambda task: self.move_in(path, game_files, task), self.moved_in,
                                                          'Large backups take a while. The Deck may be plugged in, but should not sleep now.')), 'primary'), ('Cancel', None)))

    def move_in(self, path, game_files, task):
        incoming = store.GAME / 'incoming'
        world.stop(task.report)
        store.remove(incoming)
        try:
            receipt = android.extract(path, incoming, task.report, game_files, [name for name in world.map_folders() if not (store.STATE / 'mesh-cache' / name).is_dir()])
            for folder in (incoming / 'mesh-cache').glob('*'):   # saves the download; their content is checked before use
                (store.STATE / 'mesh-cache').mkdir(exist_ok=True)
                folder.replace(store.STATE / 'mesh-cache' / folder.name)
            if (incoming / 'world.sql').is_file():
                (incoming / 'world.sql').replace(store.STATE / 'import.sql')
            if game_files and (incoming / 'client').is_dir():
                game.replace_client(incoming / 'client')
                store.write(game.RECORD, {key: value for key, value in (receipt.get('client') or {}).items() if key in ('region', 'core') and value})
        finally:
            store.remove(incoming)
        self.finish_move(task)

    def finish_move(self, task):
        """What remains after the files are here. It can be done again if something stops it."""
        details = game.record()
        if store.present(game.CLIENT) and not details.get('key_files'):
            game.register(task.report, details.get('region', ''), details.get('core', ''))
        if (store.STATE / 'import.sql').is_file():
            world.prepare(task.report, 'import')
            store.remove(store.STATE / 'import.sql')
        if game.installed() and not game.prepared():
            game.prepare(task.report)

    def moved_in(self, _):
        self.show_tab(0)
        self.push(Accounts())
        self.toast('Everything is here. Choose your account.', 8)

    def bring_database(self, path, task):
        world.stop(task.report)
        support.unpack_sql(path, store.STATE / 'import.sql', task.report)
        try:
            world.prepare(task.report, 'import')
        finally:
            store.remove(store.STATE / 'import.sql')

    def choose_client(self):
        def chosen(folder):
            self.pop()
            self.push(Work('Copying the game files', lambda task: self.take_client(folder, task), lambda _: self.toast('The game is ready')))
        self.push(Files('Choose the game folder', places(), chosen, folders=True, note='The folder that contains both PlayOnlineViewer and FINAL FANTASY XI. It is copied and not changed.'))

    def take_client(self, folder, task):
        game.copy_client(folder, task.report)
        store.remove(game.RECORD)
        game.register(task.report)
        game.prepare(task.report)

    def prepare_windows(self):
        self.push(Work('Preparing the Windows environment', lambda task: game.prepare(task.report), lambda _: self.toast('The game is ready')))

    def renew_windows(self):
        def work(task):
            if not game.record().get('key_files'):
                game.register(task.report)
            game.renew()
            game.register(task.report, game.record().get('region', ''), game.record().get('core', ''))
            game.prepare(task.report)
        self.push(Work('Preparing the Windows environment', work, lambda _: self.toast('The game is ready')))

    def updated_world(self, task):
        world.stop(task.report)
        world.save_point(task.report, self.settings['checkpoint_keep'])
        world.prepare(task.report, 'copy-current', world.active().get('expected_client', ''))

    def back_up(self, task):
        world.stop(task.report)
        world.save_point(task.report, self.settings['checkpoint_keep'])

    # Playing
    def play(self):
        self.failure = ''
        self.push(Starting())

    def game_started(self, job):
        """The game's window is there. The launcher's own window steps aside and listens for the companion button."""
        self.job, self.played = job, True
        self.push(Playing())
        self.window.hide()
        self.visible = False

    def game_ended(self):
        job, self.job = self.job, None
        self.close_panels(show_game=False)
        if self.mailbox:
            self.mailbox.close()
            self.mailbox = None
        self.show_tab(0)
        self.visible = True
        self.window.show()
        if job.code() and store.read(store.GAME / 'logs/client-launch.json').get('status') == 'failed':
            self.failure = game.failure(job)
        if not self.settings['keep_world']:
            self.push(Work('Saving the world', lambda task: world.stop(task.report)))

    def tick(self):
        if self.job is not None and self.job.code() is not None:
            self.game_ended()
        self.ticks += 1
        if self.ticks % 8 == 0 and not host.locked(world.RUN / 'owner.lock'):
            # The script that started this is gone, and the world is about to save and stop because of that.
            print('The host script has ended', flush=True)
            if self.job is not None:
                self.job.stop()
            self.quit()

    # The companion panels
    def watch(self, event):
        """The companion button works while the game has the screen."""
        if event[0] in ('pad', 'pad-up'):
            (self.down.add if event[0] == 'pad' else self.down.discard)(event[1])
            chord = support.chord_buttons(self.settings['chord'])
            if event[0] == 'pad' and self.job is not None and chord and event[1] in chord and chord <= self.down:
                if self.before is None:
                    self.open_panels()
                    return True
                if len(chord) > 1:   # a single button has another use inside the panels; there, B goes back
                    self.close_panels()
                    return True
        return not self.visible and event[0] not in ('quit', 'window')

    def toggle_panels(self):
        if self.job is not None:
            self.open_panels() if self.before is None else self.close_panels()

    def open_panels(self):
        self.before = self.occasion([('Squad', 'people', Squad), ('Map', 'map', Map), ('Inventory', 'bag', Inventory), ('Guilds', 'guild', Guilds), ('Actions', 'pad', Actions), ('Game', 'game', Session)],
                                    PanelTheme, 'LSB')
        self.show_tab(self.panel)
        self.visible = True
        self.window.show()

    def close_panels(self, show_game=True):
        if self.before is None:
            return
        self.panel = self.tab
        self.return_to(self.before)
        self.before = None
        if show_game:
            self.window.hide()
            self.visible = False

    def press_in_game(self, kind, value):
        self.close_panels()
        threading.Thread(target=lambda: (time.sleep(.35), support.press_keys(kind, value)), daemon=True).start()   # once the game has the keyboard again

    # Leaving
    def closing(self):
        self.leave()

    def leave(self):
        if self.leaving:
            return
        self.leaving = True

        def work(task):
            if self.job is not None:
                self.job.stop()
                while self.job.code() is None:
                    time.sleep(.1)
            world.stop(task.report)
            if world.point_due(self.settings['checkpoint_days']):
                world.save_point(task.report, self.settings['checkpoint_keep'])
            if self.played:   # names and levels for the first page
                world.refresh_players(task.report)
        self.push(Work('Saving the world', work, lambda _: self.quit(), failed=lambda error: self.quit(), note='LSB closes by itself in a moment.'))

    def add_to_steam(self):
        answer = host.ask('add-to-steam', 30)
        if answer == 'ok':
            store.write(store.LAUNCHER / 'steam.json', dict(added=True))
            self.alert('LSB is in Steam', 'You find it in your library under Non-Steam. In Game Mode, leave “Force the use of a specific Steam Play compatibility tool” off.')
        else:
            self.alert('Steam did not take it', f"Add it by hand: in Steam, choose Games, “Add a Non-Steam Game to My Library”, Browse, and then {os.environ.get('LSB_HOME', '')}/LSB.desktop")

    # Versions
    def look_for_update(self):
        def found(new):
            if new is None:
                return self.alert('You have the newest version', f'LSB {self.version}')
            self.push(Dialog(f"LSB {new['version']}", f"The download is {size(new['bytes'])}. Your world, game and settings stay as they are.", ('Install it', self.install_update, 'primary'), ('Not now', None)))

        def work(task):
            task.report('Asking GitHub', None)
            return update.look(self.version)
        self.push(Work('Looking for a new version', work, found))

    def install_update(self):
        ready = lambda _: self.push(Dialog('The new version is ready', 'LSB closes and opens again with it.', ('Open the new version', self.restart, 'primary'), ('Later', None)))
        self.push(Work('Installing the new version', lambda task: update.install(task.report), ready, 'The present version stays in place until the new one is complete.'))

    def restart(self):
        """The world must not go on with the files of another version."""
        self.push(Work('Saving the world', lambda task: world.stop(task.report), lambda _: self.quit(75)))

    def use_previous(self):
        self.push(Dialog('Go back to the version before?', 'LSB opens again with it. Your world, game and settings stay. If your world was updated since, that version may not start it; the backups help then.',
                         ('Go back', lambda: self.restart() if host.ask('use-previous', 10) == 'ok' else self.alert('That did not work', 'The version before is no longer here.'), 'danger'), ('Stay here', None, 'primary')))


def main():
    app = Launcher()
    if app.settings['autoplay'] and world.active() and game.prepared() and app.settings['account'] and '--menu' not in sys.argv:
        app.play()
    sys.exit(app.run())


class Session(Screen):
    """The companion's page about the running game itself."""
    title, kicker, leaves = 'This session', 'COMPANION', True

    def back(self):
        self.app.close_panels()

    def poll(self):
        self.count = (getattr(self, 'count', 0) + 1) % 4
        return self.count == 0

    def build(self, ui):
        ui.button('return', 'Back to the game', self.app.close_panels, icon='play', style='primary', height=84)
        data = pace.read()
        ui.text(pace.describe(data), 'body', 'accent')
        if pace.live(data):
            ui.choice('rate', 'Frame rate', [('auto', 'Automatic'), ('60', '60, steady'), ('30', '30, steady')], pace.current(data), self.rate, 'Changes at once.')
        rules = world.Rules()
        ui.button('rules', 'Solo rules', lambda: self.app.push(Rules()), 'Many of them take effect at once.', icon='settings', enabled=bool(rules.rules))
        ui.button('end', 'End the game', lambda: self.app.push(Dialog('End the game?', 'Use /logout or /shutdown in the game when you can. This closes it from outside; the world still saves your character.',
                  ('End it', lambda: self.app.job and self.app.job.stop(), 'danger'), ('Keep playing', None, 'primary'))), icon='cross', style='danger')

    def rate(self, choice):
        if pace.choose(choice):
            self.app.settings['frame_rate'] = choice


class Playing(Screen):
    title, kicker = 'Final Fantasy XI is running', 'NOW PLAYING'

    def build(self, ui):
        ui.text('The world is saved when you leave the game. This window stays out of the way.', 'body', 'muted')
        ui.gap()
        ui.button('stop', 'End the game', lambda: self.app.push(Dialog('End the game?', 'Use the game’s own /logout or /shutdown when you can. This closes it from outside; the world still saves your character.',
                  ('End it', lambda: self.app.job and self.app.job.stop(), 'danger'), ('Keep playing', None, 'primary'))))

    def back(self):
        pass
