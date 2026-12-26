"""Plays through the real launcher, window and all, instead of a person. smoke.sh starts it in the launcher's place:

    drive.py <fresh | party | android | again | loader | upgrade | newer | back | older | leave> ...
"""
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback

sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).resolve().parent))
from launcher import app as launcher, game, store, support, ui, world  # noqa: E402
from pad import Pad  # noqa: E402
from player import Player, database  # noqa: E402

ACCOUNT, PASSWORD = 'tester', 'My Pass_1'
HERE = Path(__file__).resolve().parent
SHOTS = HERE / 'shots'
BEGAN = time.monotonic()


def say(*words):
    print(f'[{time.monotonic() - BEGAN:6.1f}s]', *words, flush=True)


class Driver:
    def __init__(self, app):
        self.app, self.shots = app, 0
        try:
            self.pad = Pad()
            time.sleep(1.5)
            for node in sorted(Path('/dev/input').glob('event*')):
                try:
                    os.close(os.open(node, os.O_RDONLY))
                    say(node.name, 'can be read')
                except OSError as error:
                    say(node.name, error.strerror)
        except OSError as error:
            self.pad = None
            say('no virtual controller here:', error)

    # What a person sees and does
    def do(self, call):
        """Run something in the launcher's own thread and wait for it."""
        done, result = threading.Event(), []

        def work():
            try:
                result.append(call())
            finally:
                done.set()
        self.app.later(work)
        if not done.wait(20) or not result:
            raise AssertionError('The launcher no longer answers')
        return result[0]

    def labels(self):
        return [cell.label for cell, *_ in self.app.rects.values() if getattr(cell, 'label', '')]

    def until(self, what, condition, seconds=30):
        end, told = time.monotonic() + seconds, None
        while time.monotonic() < end:
            if condition():
                return
            screen = self.app.screen
            if isinstance(screen, ui.Dialog) and screen.title in ('That did not work',):
                raise AssertionError(f'While waiting for {what}: {screen.text}')
            text = getattr(getattr(screen, 'task', None), 'text', None)
            if text and text != told:
                told = text
                say('   ', text)
            time.sleep(.1)
        self.shot('stuck')
        raise AssertionError(f'{what} did not happen in {seconds} seconds. On screen: {self.app.screen.title!r} {self.labels()}')

    def see(self, label, seconds=30):
        self.until(f'“{label}”', lambda: not getattr(self.app.screen, 'waiting', False) and any(text.startswith(label) for text in self.labels()), seconds)

    def press(self, label, seconds=30):
        self.see(label, seconds)

        def focus():
            app = self.app
            app.screen.focus = next(key for key, (cell, *_) in app.rects.items() if getattr(cell, 'label', '').startswith(label))
            app.rail_focus, app.dirty = False, True
            app.draw()
            return True
        self.do(focus)
        if self.pad:
            self.pad.tap('a')
        else:
            self.do(lambda: self.app.act('accept') or True)
        time.sleep(.2)

    def type(self, text):
        self.until('the keyboard', lambda: isinstance(self.app.screen, ui.Keyboard))
        self.do(lambda: self.app.screen.handle(('text', text)) or True)
        self.do(lambda: self.app.screen.handle('menu') or True)
        time.sleep(.2)

    def tab(self, name):
        self.do(lambda: self.app.show_tab([tab[0] for tab in self.app.tabs].index(name)) or True)
        time.sleep(.4)

    def shot(self, name):
        SHOTS.mkdir(exist_ok=True)
        self.shots += 1
        self.do(lambda: self.app.draw() or self.app.canvas.picture.write_to_png(str(SHOTS / f'{os.environ.get("LSB_TEST_NAME", "x")}-{self.shots:02d}-{name}.png')) or True)

    @staticmethod
    def expect(what, truth, detail=''):
        if not truth:
            raise AssertionError(f'{what} {detail}')
        say('ok:', what)

    # The ways through
    def fresh(self):
        self.see('Bring everything from LSB Android')
        self.shot('welcome')
        if self.pad:
            self.controller()
        self.press('1. The world')
        self.until('the new world', lambda: world.active() and len(self.app.stack) == 1, 1500)
        self.shot('world')
        self.press('2. The game files')
        self.press('Downloads')
        self.press('stand-in')
        self.press('Use this folder')
        self.until('the game files', lambda: game.prepared() and len(self.app.stack) == 1, 600)
        self.press('3. Your account')
        self.press('Name')
        self.type(ACCOUNT)
        self.press('Password')
        self.type(PASSWORD)
        self.press('Create this account')
        self.until('the account', lambda: self.app.settings['account'] == ACCOUNT and len(self.app.stack) == 1, 120)
        self.expect('the account is in the list', [player['login'] for player in world.players()] == [ACCOUNT], world.players())
        self.play()
        self.play()   # a second time, with the world awake
        self.tab('Backups')
        self.press('Back up now')
        self.until('the backup', lambda: world.checkpoints() and len(self.app.stack) == 1, 300)
        self.shot('backups')
        self.press('Today')
        self.press('Go back to this')
        self.until('the way back', lambda: len(self.app.stack) == 1, 300)
        self.expect('the world is the one from the backup', [player['login'] for player in world.players()] == [ACCOUNT])
        self.pages()

    def android(self):
        self.press('Bring everything from LSB Android')
        self.press('Downloads')
        self.press('lsb-complete-session.zip')
        self.press('Start')
        self.until('the end of the move', lambda: isinstance(self.app.screen, launcher.Accounts), 1200)
        self.shot('moved-in')
        self.press(ACCOUNT)
        self.press('Enter the password')
        self.type(PASSWORD)
        self.until('the way back to the first page', lambda: len(self.app.stack) == 1)
        self.play()

    def again(self):
        """With everything in place, as on any other day, and with the frame rate control loaded into the game."""
        self.app.settings['frame_rate'] = 'auto'
        self.play()

    def newer(self):
        """This version brings a newer world. The one in use is copied into it, with everything in it."""
        self.expect('a newer world is offered', world.update_available())
        before = world.active()['generation']
        self.press('Update your world')
        self.press('Update')
        self.until('the updated world', lambda: world.active()['generation'] != before and len(self.app.stack) == 1, 600)
        self.expect('the account moved along', [player['login'] for player in world.players()] == [ACCOUNT], world.players())
        self.expect('there is nothing newer left', not world.update_available())
        self.play()

    def upgrade(self):
        """Look for a new version, install it, and come back as that version. This runs in both of them."""
        app = self.app
        self.tab('Settings')
        self.press('Look for a new version')
        self.until('an answer', lambda: isinstance(app.screen, ui.Dialog), 60)
        say(app.version, 'hears:', app.screen.title)
        if app.screen.title == 'You have the newest version':
            return self.press('OK')
        self.shot('offer')
        self.press('Install it')
        self.until('the new version', lambda: isinstance(app.screen, ui.Dialog) and app.screen.title == 'The new version is ready', 300)
        self.press('Open the new version')
        self.change_over()

    def back(self):
        """Go back to the version before. This, too, runs in both."""
        marker = HERE / 'went-back'
        if marker.exists():
            marker.unlink()
            return say('ok: back in', self.app.version)
        self.tab('Settings')
        self.press('Go back to the version before')
        marker.touch()
        self.press('Go back')
        self.change_over()

    def change_over(self):
        self.until('the end of this version', lambda: not self.app.running, 60)
        raise SystemExit   # the other version goes on

    def older(self):
        self.expect('an older version does not offer its older world', not world.update_available())
        self.expect('the account is still there', [player['login'] for player in world.players()] == [ACCOUNT], world.players())

    def loader(self):
        """The real loader, which LSB fetches when the game folder has none. It signs in to the world; then there is no game to start."""
        self.tab('Game')
        self.press('Replace the game files')
        self.press('Downloads')
        self.press('without-loader')
        self.press('Use this folder')
        self.until('the game files with the real loader', lambda: game.prepared() and len(self.app.stack) == 1, 300)
        self.expect('the loader is the known version', game.record()['key_files'][game.record()['loader']] == game.LOADER['sha256'], game.record())
        self.tab('Play')
        self.press('Play')
        seen = set()

        def over():
            seen.add((store.read(store.GAME / 'session/status.json').get('message') or ''))
            return self.app.failure or self.app.job is not None and not self.app.visible
        self.until('the end of the sign-in', over, 300)
        say('the loader was told:', *sorted(text for text in seen if 'login' in text.lower() or 'sign' in text.lower()), '| then:', self.app.failure or 'a window')
        self.expect('the world accepted the sign-in', any('login accepted' in text for text in seen), seen)

    def controller(self):
        """Every kind of input that the launcher takes from a controller, through the kernel."""
        app, sdl = self.app, self.app.sdl.lib
        say('SDL counts', self.do(lambda: sdl.SDL_NumJoysticks()) or 'no', 'controllers')
        self.do(lambda: app.show_tab(0) or True)
        self.pad.tap('rb')
        self.until('RB to change the section', lambda: app.tab == 1, 3)
        self.pad.tap('lb')
        self.until('LB to change it back', lambda: app.tab == 0, 3)
        first = app.screen.focus
        self.pad.tap('down')
        self.until('the cross to move the focus', lambda: app.screen.focus != first, 3)
        self.pad.send(3, 1, -32000)
        self.until('the stick to move it back', lambda: app.screen.focus == first, 3)
        self.pad.send(3, 1, 0)
        self.pad.tap('b')
        self.until('B to go to the sections', lambda: app.rail_focus, 3)
        self.pad.tap('a')
        self.until('A to come back', lambda: not app.rail_focus, 3)
        say('ok: the controller reaches the launcher')

    def stand_in(self):
        return store.read(store.GAME / 'session/stand-in.json')

    def start_game(self):
        app, began = self.app, time.monotonic()
        self.tab('Play')
        (store.GAME / 'session/stand-in.json').unlink(missing_ok=True)
        self.press('Play')
        self.until('the game', lambda: app.job is not None and not app.visible or app.failure, 900)
        self.expect('the game opened its window', not app.failure, app.failure)
        say(f'from Play to the game: {time.monotonic() - began:.1f} s, graphics: {app.job.status().get("graphics")}')
        self.until('pictures from the game', lambda: self.stand_in().get('frames', 0) > 20, 60)
        spent = time.process_time()
        time.sleep(2)
        spent = (time.process_time() - spent) / 2
        self.expect(f'the launcher rests while the game runs: {spent:.1%} of one core', spent < .05)

    def open_panels(self):
        app = self.app
        if self.pad:
            self.pad.tap('rb')
        else:
            support.press_keys('key', 'F12')
        self.until('the companion panels', lambda: app.visible and app.before is not None, 5)
        time.sleep(1.5)

    def close_panels(self):
        if self.pad:
            self.pad.tap('b')
        else:
            support.press_keys('key', 'F12')
        self.until('the game again', lambda: not self.app.visible, 5)

    def end_game(self):
        app = self.app
        time.sleep(.5)
        support.press_keys('key', 'Escape')   # the stand-in ends with it, as the game does with /shutdown
        self.until('the end of the game', lambda: app.visible and app.job is None, 30)
        self.expect('the game ended well', not app.failure, app.failure)
        self.expect('the world stays awake', world.ready())

    def play(self):
        self.start_game()
        seen = self.stand_in()
        say('the game sees', json.dumps(seen))
        self.expect('the picture has the size of the screen', (seen['width'], seen['height']) == (1280, 800))
        self.expect('LSB’s settings are in the registry', seen['padmode'].startswith('1,1,0,0,0,1') and seen['background'] == 2560)
        if Path('/run/pulse.sock').exists():
            self.until('sound from the game', lambda: self.stand_in().get('heard', 0) > 3, 10)
            say('ok: the game plays sound')
        if self.pad:
            self.pad.tap('y', .5)
            self.until('the game to feel the controller', lambda: self.stand_in().get('buttons', 0) & 0x8000, 5)
            say('ok: the controller reaches the game')
        self.open_panels()
        self.shot('panels')
        say('panels:', self.app.screen.title, self.labels()[:6])
        self.close_panels()
        self.end_game()

    def party(self):
        """The panels with a character in the world: everything they show comes from the running server."""
        app = self.app
        self.start_game()
        player = Player('/opt/lsb-world', ACCOUNT, PASSWORD, database('/data'))
        player.enter()
        player.stay()
        say('ok: a new character entered the world')
        time.sleep(3)
        self.open_panels()
        self.press('Refresh')
        self.until('the roster', lambda: app.screen.title.startswith('Testa'), 20)
        if not any(label.startswith('1  ') for label in self.labels()):
            self.press('Create')
            self.press('Name')
            self.type('arya')
            self.press('Create')
        self.see('1  Arya', 20)
        self.shot('squad')
        self.press('1  Arya')
        self.until('the squadmate', lambda: app.screen.title.startswith('Arya'), 20)
        self.shot('squadmate')
        self.tab('Map')
        self.until('the live map', lambda: getattr(app.screen, 'zone', None) is not None and app.screen.place, 30)
        time.sleep(2)
        self.shot('map')
        say('ok: the live map shows', app.screen.title, 'with', app.screen.zone.floors.count(), 'floors')
        self.tab('Inventory')
        self.until('the inventory', lambda: 'gil' in app.screen.title, 20)
        self.shot('inventory')
        self.tab('Guilds')
        self.until('the guilds', lambda: len(self.labels()) > 4, 20)
        self.shot('guilds')
        self.tab('Actions')
        self.shot('actions')
        self.tab('Game')
        self.shot('session')
        self.do(lambda: app.close_panels() or True)
        self.expect('the character is still there', player.there())
        player.leave()
        self.end_game()

    def pages(self):
        """Every page once, down to its end."""
        for tab in ('Play', 'World', 'Game', 'Backups', 'Settings', 'Help'):
            self.tab(tab)
            self.shot(tab.lower())
        self.tab('World')
        self.press('Solo rules')
        self.expect('the solo rules are there', len(self.labels()) > 5, self.labels())
        self.shot('rules')
        self.tab('Settings')
        self.press('Show what takes space')
        self.until('the sizes', lambda: not self.app.screen.busy, 60)
        self.shot('space')
        self.tab('Help')
        self.press('Save a report')
        self.press('OK')
        self.expect('a report was saved', any((store.DATA / 'reports').glob('*.zip')))

    def leave(self):
        self.tab('Leave')
        self.press('Save and leave')


def main():
    app = launcher.Launcher()
    driver = Driver(app)
    code = [1]

    def work():
        try:
            for name in sys.argv[1:]:
                say('==', name)
                getattr(driver, name)()
            code[0] = 0
        except SystemExit:
            code[0] = 0
        except BaseException:
            traceback.print_exc()
            print('labels', driver.labels(), flush=True)
            app.later(lambda: app.quit(0))
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    end = app.run()
    thread.join(10)
    (HERE / 'result').write_text(str(code[0]))
    sys.exit(end)


main()
