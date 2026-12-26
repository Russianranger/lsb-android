"""A small interface toolkit. A screen describes its rows each time it is drawn; this module lays them out, moves
the focus with a controller, keys, mouse or touch, scrolls, and shows dialogs, an on-screen keyboard and files."""
import os
from pathlib import Path
import queue
import threading
import time
import traceback

from . import sdl
from .draw import Canvas, FONTS, PanelTheme, Theme, line_height, shorten, text_width, wrap

KEYS = {13: 'accept', 1073741912: 'accept', 27: 'back', 1073741906: 'up', 1073741905: 'down', 1073741904: 'left', 1073741903: 'right',
        9: 'next', 8: 'erase', 1073741899: 'page-up', 1073741902: 'page-down', 1073741898: 'home', 1073741901: 'end'}
PADS = {'a': 'accept', 'b': 'back', 'x': 'x', 'y': 'y', 'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right',
        'lb': 'previous-tab', 'rb': 'next-tab', 'menu': 'menu', 'view': 'view', 'l3': 'l3', 'r3': 'r3'}
REPEATING = ('up', 'down', 'left', 'right')


# --- Cells -------------------------------------------------------------------------------------------------------
class Cell:
    key, focusable, weight, enabled = None, False, 1, True

    def height(self, width):
        return 0

    def draw(self, canvas, x, y, w, h, focused):
        pass

    def press(self):
        pass

    def nudge(self, step):
        """Left and right change a value here. False lets the focus move instead."""
        return False


class Text(Cell):
    def __init__(self, text, font='body', color=None, align='left', weight=1):
        self.text, self.font, self.color, self.align, self.weight = str(text), font, color, align, weight

    def height(self, width):
        return len(wrap(self.text, self.font, width)) * line_height(self.font)

    def draw(self, canvas, x, y, w, h, focused):
        color = getattr(canvas.theme, self.color) if isinstance(self.color, str) else self.color
        canvas.paragraph(x, y, w, self.text, self.font, color, self.align)


class Notice(Cell):
    """A framed message with an icon."""
    def __init__(self, text, icon='warning', color='gold'):
        self.text, self.icon, self.color = str(text), icon, color

    def height(self, width):
        return len(wrap(self.text, 'small', width - 74)) * line_height('small') + 26

    def draw(self, canvas, x, y, w, h, focused):
        color = getattr(canvas.theme, self.color)
        canvas.box(x, y, w, h, canvas.theme.surface, canvas.theme.border)
        canvas.icon(self.icon, x + 18, y + h / 2 - 13, 26, color)
        canvas.paragraph(x + 58, y + 13, w - 74, self.text, 'small')


class Button(Cell):
    focusable = True

    def __init__(self, key, label, action, detail='', icon=None, style='normal', enabled=True, value='', weight=1, align=None, height=0):
        self.key, self.label, self.action, self.detail, self.icon = key, label, action, detail, icon
        self.style, self.enabled, self.value, self.weight, self.minimum = style, enabled, value, weight, height
        self.align = align or ('left' if detail or icon or value else 'center')

    def inner(self, width):
        return width - 36 - (44 if self.icon else 0) - (text_width(self.value, 'body') + 22 if self.value else 0)

    def height(self, width):
        text = line_height('button') + (len(wrap(self.detail, 'small', self.inner(width))) * line_height('small') if self.detail else 0)
        return max(self.minimum, text + 28)

    def draw(self, canvas, x, y, w, h, focused):
        theme = canvas.theme
        face, edge, ink = theme.surface, theme.border, theme.text
        gradient = theme.gradient and theme.gradient[self.style == 'selected']
        if self.style == 'primary' and self.enabled:
            face, edge, ink, gradient = theme.primary, theme.primary, theme.primary_text, None
        elif self.style == 'selected':
            face, edge = theme.selected, theme.selected_border
        elif self.style == 'danger':
            ink = theme.alert
        if not self.enabled:
            ink = theme.disabled
        canvas.box(x, y, w, h, face, edge, gradient=gradient)
        if focused:
            canvas.box(x - 5, y - 5, w + 10, h + 10, None, theme.text if self.style == 'primary' else theme.accent, 3, 14)
        left, inner = x + 18, self.inner(w)
        if self.icon:
            canvas.icon(self.icon, left, y + h / 2 - 14, 28, ink if self.style == 'primary' else theme.accent if self.enabled else ink)
            left += 44
        lines = wrap(self.detail, 'small', inner) if self.detail else ()
        top = y + (h - line_height('button') - len(lines) * line_height('small')) / 2
        canvas.text(left, top, self.label, 'button', ink, self.align, inner)
        soft = ink if self.style == 'primary' else theme.muted if self.enabled else ink
        for index, line in enumerate(lines):
            canvas.text(left, top + line_height('button') + index * line_height('small'), line, 'small', soft, self.align, inner)
        if self.value:
            canvas.text(x + 18, y + (h - line_height('body')) / 2, self.value, 'body', soft, 'right', w - 36)

    def press(self):
        if self.enabled and self.action:
            self.action()


class Toggle(Button):
    def __init__(self, key, label, value, changed, detail='', enabled=True):
        super().__init__(key, label, lambda: changed(not value), detail, enabled=enabled, align='left')
        self.on = bool(value)

    def inner(self, width):
        return width - 36 - 84

    def draw(self, canvas, x, y, w, h, focused):
        super().draw(canvas, x, y, w, h, focused)
        theme, left, top = canvas.theme, x + w - 80, y + h / 2 - 16
        canvas.box(left, top, 60, 32, theme.accent if self.on else theme.background, theme.accent if self.on else theme.muted, r=16)
        canvas.box(left + (32 if self.on else 5), top + 5, 22, 22, theme.background if self.on else theme.muted, r=11)


class Choice(Button):
    """One of a few values. Left and right change it; A shows them all."""
    def __init__(self, key, label, options, value, changed, detail='', enabled=True, app=None):
        super().__init__(key, label, self.open, detail, enabled=enabled, align='left')
        self.options, self.current, self.changed, self.app = list(options), value, changed, app
        self.shown = next((text for option, text in self.options if option == value), str(value))

    def inner(self, width):
        return width - 36 - min(width * .5, max(text_width(text, 'body') for _, text in self.options) + 70)

    def draw(self, canvas, x, y, w, h, focused):
        super().draw(canvas, x, y, w, h, focused)
        room = w - 36 - self.inner(w)
        left, top = x + w - 18 - room, y + (h - line_height('body')) / 2
        color = canvas.theme.accent if self.enabled else canvas.theme.disabled
        if focused and self.enabled:
            canvas.icon('back', left + 8, y + h / 2 - 11, 22, color)
            canvas.icon('next', left + room - 24, y + h / 2 - 11, 22, color)
        canvas.text(left + 30, top, self.shown, 'body', color, 'center', room - 56)

    def nudge(self, step):
        if not self.enabled:
            return True
        values = [option for option, _ in self.options]
        index = values.index(self.current) + step if self.current in values else 0
        if 0 <= index < len(values):
            self.changed(values[index])
        return True

    def open(self):
        self.app.push(Picker(self.label, self.options, self.current, self.changed))


class Field(Button):
    """A line of text that opens the keyboard."""
    def __init__(self, key, label, value, changed, app, secret=False, limit=64, allowed=None, detail='', hint='', enabled=True):
        shown = '•' * len(value) if secret else value
        super().__init__(key, label, lambda: app.push(Keyboard(label, value, changed, secret, limit, allowed, hint)), detail,
                         value=shown or hint or 'Not set', enabled=enabled, align='left')


class Progress(Cell):
    def __init__(self, fraction, text='', font='small'):
        self.fraction, self.text, self.font = fraction, text, font

    def height(self, width):
        return 22 + (len(wrap(self.text, self.font, width)) * line_height(self.font) + 8 if self.text else 0)

    def draw(self, canvas, x, y, w, h, focused):
        theme = canvas.theme
        canvas.box(x, y + 4, w, 14, theme.rail, theme.border, r=7)
        if self.fraction is None:   # working, without a known end
            size, place = w * .25, (time.monotonic() * .45) % 1.25 - .25
            start, end = max(0, place) * w, min(1, place + .25) * w
            if end - start > 8:
                canvas.box(x + start + 2, y + 6, end - start - 4, 10, theme.accent, r=5)
        elif self.fraction > 0:
            canvas.box(x + 2, y + 6, max(10, (w - 4) * min(1, self.fraction)), 10, theme.accent, r=5)
        if self.text:
            canvas.paragraph(x, y + 28, w, self.text, self.font, theme.muted)


class Step(Cell):
    """One line of a checklist: done, active, waiting or failed."""
    def __init__(self, label, state, detail=''):
        self.label, self.state, self.detail = label, state, detail

    def height(self, width):
        return line_height('strong') + (len(wrap(self.detail, 'small', width - 52)) * line_height('small') if self.detail else 0) + 14

    def draw(self, canvas, x, y, w, h, focused):
        theme = canvas.theme
        icon, color = {'done': ('check', theme.accent), 'failed': ('cross', theme.alert), 'active': ('next', theme.gold)}.get(self.state, (None, theme.disabled))
        if icon:
            canvas.icon(icon, x + 6, y + 5, 26, color)
        else:
            canvas.box(x + 13, y + 13, 11, 11, theme.disabled, r=6)
        canvas.text(x + 52, y + 4, self.label, 'strong', theme.text if self.state != 'waiting' else theme.disabled, width=w - 52)
        if self.detail:
            canvas.paragraph(x + 52, y + 4 + line_height('strong'), w - 52, self.detail, 'small', theme.alert if self.state == 'failed' else theme.muted)


class Gap(Cell):
    def __init__(self, size=0, weight=1):
        self.size, self.weight = size, weight

    def height(self, width):
        return self.size


class Drawing(Cell):
    """Something that draws itself, such as a map."""
    def __init__(self, key, height, paint, press=None, focusable=False, weight=1):
        self.key, self.size, self.paint, self.action, self.focusable, self.weight = key, height, paint, press, focusable, weight

    def height(self, width):
        return self.size

    def draw(self, canvas, x, y, w, h, focused):
        self.paint(canvas, x, y, w, h, focused)

    def press(self):
        if self.action:
            self.action()


class Rows:
    """What a screen fills in build()."""
    def __init__(self, app):
        self.app, self.rows = app, []

    def row(self, *cells):
        self.rows.append(cells)

    def text(self, *args, **options):
        self.row(Text(*args, **options))

    def heading(self, text):
        self.row(Gap(8))
        self.row(Text(text, 'heading', 'gold'))

    def notice(self, *args, **options):
        self.row(Notice(*args, **options))

    def button(self, *args, **options):
        self.row(Button(*args, **options))

    def toggle(self, *args, **options):
        self.row(Toggle(*args, **options))

    def choice(self, *args, **options):
        self.row(Choice(*args, app=self.app, **options))

    def field(self, *args, **options):
        self.row(Field(*args, app=self.app, **options))

    def progress(self, *args, **options):
        self.row(Progress(*args, **options))

    def step(self, *args, **options):
        self.row(Step(*args, **options))

    def gap(self, size=10):
        self.row(Gap(size))


# --- Screens -----------------------------------------------------------------------------------------------------
class Screen:
    title, kicker, modal, busy, hints = '', 'LAUNCHER', False, False, ()
    leaves = False   # going back from the first page ends the occasion instead of moving to the sections

    def __init__(self):
        self.focus, self.scroll, self.app = None, 0, None

    def build(self, ui):
        pass

    def poll(self):
        """Called four times a second. True asks for a new picture."""
        return False

    def handle(self, action):
        """A chance to use an action before the toolkit does. True means used."""
        return False

    def back(self):
        self.app.pop()

    def opened(self):
        pass


class Dialog(Screen):
    """A question or a message over the current screen."""
    modal, width = True, 760

    def __init__(self, title, text, *buttons, icon=None):
        super().__init__()
        self.title, self.text, self.buttons, self.icon = title, text, buttons or (('OK', None, 'primary'),), icon
        # Never start on a choice that loses something.
        self.focus = next((f'dialog:{index}' for index, button in enumerate(self.buttons) if button[2:] != ('danger',)), None)

    def build(self, ui):
        ui.text(self.text)
        ui.gap(8)
        for index, (label, action, *style) in enumerate(self.buttons):
            ui.button(f'dialog:{index}', label, lambda action=action: self.choose(action), style=style[0] if style else 'normal')

    def choose(self, action):
        self.app.pop(self)
        if action:
            action()


class Picker(Screen):
    modal, width = True, 700

    def __init__(self, title, options, current, changed):
        super().__init__()
        self.title, self.options, self.changed = title, options, changed
        self.focus = next((f'pick:{index}' for index, (value, _) in enumerate(options) if value == current), None)
        self.current = current

    def build(self, ui):
        for index, (value, label) in enumerate(self.options):
            ui.button(f'pick:{index}', label, lambda value=value: self.choose(value), style='selected' if value == self.current else 'normal', align='left')

    def choose(self, value):
        self.app.pop(self)
        self.changed(value)


class Keyboard(Screen):
    """Typing with a controller, touch or real keys."""
    modal, width, bottom = True, 1120, True
    LAYERS = (('1234567890-_', 'qwertyuiop@#', "asdfghjkl;'\"", 'zxcvbnm,./?!'),
              ('1234567890+=', 'QWERTYUIOP$%', 'ASDFGHJKL:&*', 'ZXCVBNM<>()~'))

    def __init__(self, title, value, done, secret=False, limit=64, allowed=None, hint=''):
        super().__init__()
        self.title, self.value, self.done, self.secret, self.limit, self.allowed, self.hint = title, value, done, secret, limit, allowed, hint
        self.layer, self.shown, self.focus = 0, not secret, 'key:1:0'
        self.hints = (('X', 'Erase'), ('Y', 'Space'), ('L3', 'Shift'), ('menu', 'Done'))

    def build(self, ui):
        shown = self.value if self.shown else '•' * len(self.value)

        def paint(canvas, x, y, w, h, focused):
            canvas.box(x, y, w, h, canvas.theme.rail, canvas.theme.accent)
            text = shown
            while text_width(text, 'big') > w - 50 and text:
                text = text[1:]
            canvas.text(x + 18, y + (h - line_height('big')) / 2, text or self.hint, 'big', None if text else canvas.theme.disabled, width=w - 40)
            if text or not self.hint:
                canvas.fill(x + 21 + text_width(text, 'big'), y + 13, 2.5, h - 26, canvas.theme.accent)
        ui.row(Drawing(None, 58, paint))
        for number, line in enumerate(self.LAYERS[self.layer]):
            ui.row(*(Button(f'key:{number}:{index}', letter, lambda letter=letter: self.type(letter), height=58) for index, letter in enumerate(line)))
        ui.row(Button('key:shift', 'Shift', self.shift, style='selected' if self.layer else 'normal', weight=2, height=58),
               Button('key:space', 'Space', lambda: self.type(' '), weight=4, height=58),
               Button('key:erase', 'Erase', self.erase, weight=2, height=58),
               *([Button('key:show', 'Hide' if self.shown else 'Show', self.show, weight=2, height=58)] if self.secret else []),
               Button('key:done', 'Done', self.finish, style='primary', weight=3, height=58))

    def type(self, text):
        for letter in text:
            if len(self.value) < self.limit and letter.isprintable() and (self.allowed is None or self.allowed(letter)):
                self.value += letter

    def shift(self):
        self.layer = 1 - self.layer

    def show(self):
        self.shown = not self.shown

    def erase(self):
        self.value = self.value[:-1]

    def finish(self):
        self.app.pop(self)
        self.done(self.value)

    def handle(self, action):
        if isinstance(action, tuple) and action[0] == 'text':
            self.type(action[1])
        elif action in ('x', 'erase'):
            self.erase()
        elif action == 'y':
            self.type(' ')
        elif action == 'l3':
            self.shift()
        elif action in ('menu', 'enter-key'):
            self.finish()
        else:
            return False
        return True


class Files(Screen):
    """Choose a file or a folder."""
    kicker = 'CHOOSE'

    def __init__(self, title, places, chosen, accept=None, folders=False, note=''):
        super().__init__()
        self.title, self.places, self.chosen, self.accept, self.folders, self.note = title, places, chosen, accept, folders, note
        self.folder, self.error = None, ''

    def back(self):
        if self.folder is None:
            return self.app.pop()
        roots = {Path(path) for _, path in self.places}
        self.focus, self.folder = 'file:' + self.folder.name, None if self.folder in roots or self.folder == self.folder.parent else self.folder.parent

    def enter(self, path):
        self.folder, self.focus, self.scroll = Path(path), None, 0

    def build(self, ui):
        if self.note:
            ui.text(self.note, 'small', 'muted')
        if self.folder is None:
            for name, path in self.places:
                ui.button('file:' + Path(path).name, name, lambda path=path: self.enter(path), str(path), icon='folder')
            return
        ui.text(str(self.folder), 'small', 'gold')
        if self.folders:
            ui.button('use', 'Use this folder', lambda: self.chosen(self.folder), icon='check', style='primary')
        ui.button('up', 'Up', self.back, icon='back')
        try:
            entries = sorted((entry for entry in os.scandir(self.folder) if not entry.name.startswith('.')),
                             key=lambda entry: (not entry.is_dir(), entry.name.lower()))
        except OSError as error:
            ui.notice(f'This folder cannot be read: {error.strerror}')
            return
        shown = 0
        for entry in entries[:800]:
            try:
                if entry.is_dir():
                    ui.button('file:' + entry.name, entry.name, lambda path=entry.path: self.enter(path), icon='folder')
                elif not self.folders and (self.accept is None or self.accept(entry.name)):
                    ui.button('file:' + entry.name, entry.name, lambda path=entry.path: self.chosen(Path(path)), icon='file', value=size(entry.stat().st_size))
                else:
                    continue
                shown += 1
            except OSError:
                continue
        if not shown:
            ui.text('Nothing to choose here.', 'body', 'muted')


def size(count):
    for unit in ('bytes', 'KB', 'MB', 'GB', 'TB'):
        if count < 1000 or unit == 'TB':
            return f'{count:.0f} {unit}' if unit in ('bytes', 'KB') or count >= 100 else f'{count:.1f} {unit}'
        count /= 1000


# --- The application ---------------------------------------------------------------------------------------------
class Task:
    """Work in a second thread. report(text, fraction) tells the screen how far it is."""
    def __init__(self, work, done):
        self.text, self.fraction, self.error, self.result, self.finished, self.cancelled = '', None, None, None, False, False
        self.done, self.work = done, work
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def report(self, text=None, fraction=None):
        if self.cancelled:
            raise InterruptedError('Stopped')
        if text is not None:
            self.text = text
        self.fraction = fraction

    def run(self):
        try:
            self.result = self.work(self)
        except BaseException as error:   # shown to the user, with the details in the log
            self.error = error
            if not isinstance(error, InterruptedError):
                traceback.print_exc()
        self.finished = True


class App:
    rail = 196

    def __init__(self, title, tabs=(), theme=Theme, fullscreen=False, size=(1280, 800)):
        self.sdl = sdl.SDL()
        self.fullscreen = fullscreen
        self.window = self.sdl.window(title, *size, fullscreen=fullscreen)
        self.tabs, self.tab, self.theme = list(tabs), 0, theme
        self.stack, self.tasks, self.calls = [], [], queue.Queue()
        self.rail_focus, self.dirty, self.running, self.code = False, True, True, 0
        self.toast_text, self.toast_until = '', 0
        self.held, self.stick, self.scroll_speed = None, {}, 0
        self.rects, self.press_at, self.dragged, self.mouse, self.drawings, self.drawing = {}, None, False, (0, 0), [], None
        self.pad_seen, self.visible, self.overflow, self.gliding = False, True, 0, False
        self.brand, self.version, self.status = 'LSB', '', None
        if self.tabs:
            self.show_tab(0)

    # Screens
    @property
    def screen(self):
        return self.stack[-1] if self.stack else None

    def show_tab(self, index, keep_rail=False):
        self.tab = index % len(self.tabs)
        self.stack = [self.tabs[self.tab][2]()]
        self.stack[0].app = self
        self.stack[0].opened()
        self.rail_focus, self.dirty = keep_rail, True

    def push(self, screen):
        screen.app = self
        self.stack.append(screen)
        screen.opened()
        self.rail_focus, self.dirty = False, True

    def pop(self, screen=None):
        if screen is not None and screen in self.stack:
            del self.stack[self.stack.index(screen):]
        elif len(self.stack) > 1:
            self.stack.pop()
        self.dirty = True

    def replace(self, screen):
        self.stack.pop()
        self.push(screen)

    def toast(self, text, seconds=4):
        self.toast_text, self.toast_until, self.dirty = text, time.monotonic() + seconds, True

    def alert(self, title, text):
        self.push(Dialog(title, text))

    def start(self, work, done=None):
        task = Task(work, done)
        self.tasks.append(task)
        return task

    def later(self, call):
        self.calls.put(call)

    def quit(self, code=0):
        self.running, self.code = False, code

    # Input
    def actions(self, event):
        kind = event[0]
        if kind == 'key':
            action = KEYS.get(event[1])
            if action == 'accept' and isinstance(self.screen, Keyboard):
                return 'enter-key'
            return action
        if kind == 'pad':
            self.pad_seen = True
            self.held = (PADS.get(event[1]), time.monotonic() + .38) if event[1] in REPEATING else None
            return PADS.get(event[1])
        if kind == 'pad-up':
            if self.held and self.held[0] == PADS.get(event[1]):
                self.held = None
        elif kind == 'axis':
            self.axis(*event[1:])
        return None

    def axis(self, name, value):
        taker = getattr(self.screen, 'axis', None)
        if self.visible and taker and taker(name, value):
            self.dirty = True
            return
        if name == 'ry':
            self.scroll_speed = value if abs(value) > .25 else 0
        if name not in ('lx', 'ly'):
            return
        before = self.stick.get(name)
        direction = None if abs(value) < (.55 if before is None else .35) else (('left', 'right'), ('up', 'down'))[name == 'ly'][value > 0]
        self.stick[name] = direction
        if direction and direction != before:
            self.pad_seen, self.held = True, (direction, time.monotonic() + .38)
            self.act(direction)
        elif not direction and before and self.held and self.held[0] == before:
            self.held = None

    def act(self, action):
        self.dirty = True
        screen = self.screen
        if screen is None or screen.handle(action):
            return
        if action in ('previous-tab', 'next-tab') and self.tabs and not screen.modal:
            return self.show_tab(self.tab + (1 if action == 'next-tab' else -1))
        if self.rail_focus:
            if action in ('up', 'down'):
                index = self.tab + (1 if action == 'down' else -1)
                if 0 <= index < len(self.tabs):
                    self.show_tab(index, keep_rail=True)
            elif action in ('right', 'accept', 'next'):
                self.rail_focus = False
            elif action == 'back' and screen.leaves:
                screen.back()
            return
        cell = self.rects.get(screen.focus, (None,))[0]
        if action == 'accept':
            if cell:
                cell.press()
        elif action == 'back':
            if len(self.stack) > 1 or screen.modal or screen.leaves or getattr(screen, 'folder', None):
                screen.back()
            elif self.tabs:
                self.rail_focus = True
        elif action in ('left', 'right'):
            if cell and cell.nudge(1 if action == 'right' else -1):
                return
            if not self.move(action) and action == 'left' and self.tabs and not screen.modal and len(self.stack) == 1:
                self.rail_focus = True
        elif action in ('up', 'down'):
            if not self.move(action):
                screen.scroll = max(0, min(self.overflow, screen.scroll + (120 if action == 'down' else -120)))
        elif action in ('page-up', 'page-down'):
            screen.scroll = max(0, min(self.overflow, screen.scroll + (500 if action == 'page-down' else -500)))

    def move(self, direction):
        screen, here = self.screen, self.rects.get(self.screen.focus)
        if here is None:
            if self.rects:
                screen.focus = next(iter(self.rects))
                return True
            return False
        _, x, y, w, h = here
        best = None
        for key, (_, cx, cy, cw, ch) in self.rects.items():
            if key == screen.focus:
                continue
            if direction in ('up', 'down'):
                ahead = cy - (y + h) if direction == 'down' else y - (cy + ch)
                aside = max(0, cx - (x + w), x - (cx + cw)) * 3 + abs(cx + cw / 2 - x - w / 2) * .05
            else:
                ahead = cx - (x + w) if direction == 'right' else x - (cx + cw)
                aside = 0 if min(y + h, cy + ch) - max(y, cy) > 0 else None
            if ahead < -1 or aside is None:
                continue
            distance = ahead + aside
            if best is None or distance < best[0]:
                best = (distance, key)
        if best is None:
            return False
        screen.focus = best[1]
        self.reveal()
        return True

    def reveal(self):
        """Scroll so that the focused cell can be seen, with a little of its neighbours."""
        found = self.rects.get(self.screen.focus)
        if not found:
            return
        _, _, y, _, h = found
        top, bottom = self.view
        if y - 60 < top:
            self.screen.scroll = max(0, self.screen.scroll - (top - y + 60))
        elif y + h + 60 > bottom:
            self.screen.scroll = min(self.overflow, self.screen.scroll + (y + h + 60 - bottom))

    def pointer(self, event):
        scale = self.canvas.scale
        kind = event[0]
        x, y = (event[-2] / scale, event[-1] / scale) if kind != 'wheel' else (0, 0)
        screen = self.screen
        if kind == 'wheel':
            under = self.drawing_at(*self.mouse) if self.mouse else None
            if under:
                under.wheel(event[1])
            else:
                screen.scroll = max(0, min(self.overflow, screen.scroll - event[1] * 90))
        elif kind == 'press' and event[1] == 1:
            self.press_at, self.dragged = (x, y, screen.scroll), False
            self.drawing = self.drawing_at(x, y)
            self.hover(x, y)
        elif kind == 'move' and self.press_at and self.drawing:
            self.drawing.drag(x - self.mouse[0], y - self.mouse[1])
            self.mouse = (x, y)
        elif kind == 'move':
            if self.press_at and abs(y - self.press_at[1]) > 14:
                self.dragged = True
            if self.dragged and self.press_at:
                screen.scroll = max(0, min(self.overflow, self.press_at[2] + self.press_at[1] - y))
            elif self.mouse != (x, y):
                self.hover(x, y)
            self.mouse = (x, y)
        elif kind == 'release' and event[1] == 1:
            pressed, self.press_at = self.press_at, None
            if not pressed or self.dragged:
                self.dragged = False
                return
            if self.tabs and not screen.modal and x < self.rail:
                for index, (top, height) in enumerate(self.rail_rows):
                    if top <= y < top + height:
                        self.show_tab(index)
                return
            if self.back_area and self.back_area[0] <= x < self.back_area[0] + self.back_area[2] and self.back_area[1] <= y < self.back_area[1] + self.back_area[3]:
                return screen.back()
            key = self.hover(x, y)
            if key is not None:
                self.rects[key][0].press()
        elif kind == 'press' and event[1] == 3:
            self.act('back')

    def drawing_at(self, x, y):
        return next((cell for cell, cx, cy, cw, ch in self.drawings if cx <= x < cx + cw and cy <= y < cy + ch), None)

    def hover(self, x, y):
        for key, (_, cx, cy, cw, ch) in self.rects.items():
            if cx <= x < cx + cw and cy <= y < cy + ch and self.view[0] <= y < self.view[1]:
                if self.screen.focus != key or self.rail_focus:
                    self.screen.focus, self.rail_focus, self.dirty = key, False, True
                return key
        return None

    # Drawing
    def layout(self, canvas, screen, x, y, w, bottom):
        """Place and draw the rows of a screen between y and bottom. Returns their full height."""
        ui = Rows(self)
        screen.build(ui)
        gap, spacing, place, placed = 12, 14, y - screen.scroll, []
        for cells in ui.rows:
            total = sum(cell.weight for cell in cells)
            room = w - spacing * (len(cells) - 1)
            widths = [room * cell.weight / total for cell in cells]
            height = max(cell.height(width) for cell, width in zip(cells, widths))
            left = x
            for cell, width in zip(cells, widths):
                placed.append((cell, left, place, width, height))
                left += width + spacing
            place += height + (gap if height else 0)
        full = place - gap - (y - screen.scroll)
        self.rects = {cell.key: (cell, cx, cy, cw, ch) for cell, cx, cy, cw, ch in placed if cell.focusable and cell.key is not None}
        self.view, self.overflow = (y, bottom), max(0, full - (bottom - y))
        self.drawings = [entry for entry in placed if getattr(entry[0], 'drag', None)]
        if screen.focus not in self.rects:
            screen.focus = next((key for key, found in self.rects.items() if found[0].enabled), next(iter(self.rects), None))
        canvas.clip(x - 10, y - 8, w + 20, bottom - y + 8)
        for cell, cx, cy, cw, ch in placed:
            if cy + ch > y - 10 and cy < bottom + 10:
                cell.draw(canvas, cx, cy, cw, ch, cell.key is not None and cell.key == screen.focus and not self.rail_focus and screen is self.screen)
        canvas.unclip()
        if self.overflow:
            length = (bottom - y) * (bottom - y) / full
            canvas.box(x + w + 14, y + (bottom - y - length) * min(1, screen.scroll / self.overflow), 5, length, canvas.theme.border, r=2.5)
        return full

    def draw(self):
        width, height = self.window.size()
        canvas = self.canvas = Canvas(width, height, self.theme)
        theme = self.theme
        canvas.fill(0, 0, canvas.width, canvas.height, theme.background)
        self.back_area = None
        base = [screen for screen in self.stack if not screen.modal]
        modals = [screen for screen in self.stack if screen.modal]
        left = 0
        if self.tabs:
            left = self.rail
            self.draw_rail(canvas)
        if base:
            self.draw_screen(canvas, base[-1], left)
        for screen in modals:
            canvas.fill(0, 0, canvas.width, canvas.height, 0x000000, .55)
            self.draw_modal(canvas, screen)
        if self.toast_text:
            if time.monotonic() > self.toast_until:
                self.toast_text = ''
            else:
                w = min(900, text_width(self.toast_text, 'body') + 60)
                x = (canvas.width - w) / 2
                canvas.box(x, canvas.height - 108, w, 52, theme.selected, theme.accent)
                canvas.text(x + 20, canvas.height - 108 + (52 - line_height('body')) / 2, self.toast_text, 'body', None, 'center', w - 40)
        self.window.show_picture(canvas.picture)
        self.dirty = False

    def draw_rail(self, canvas):
        theme = canvas.theme
        canvas.fill(0, 0, self.rail, canvas.height, theme.rail)
        canvas.fill(self.rail - 1.5, 0, 1.5, canvas.height, theme.border)
        canvas.icon('diamond', 20, 28, 26, theme.gold)
        canvas.text(56, 18, self.brand, 'brand', theme.gold)
        y, self.rail_rows = 92, []
        for index, (name, icon, _) in enumerate(self.tabs):
            active = index == self.tab
            if active:
                canvas.box(10, y, self.rail - 22, 54, theme.selected, theme.selected_border)
                if self.rail_focus:
                    canvas.box(6, y - 4, self.rail - 14, 62, None, theme.accent, 3, 13)
            canvas.icon(icon, 24, y + 14, 26, theme.accent if active else theme.muted)
            canvas.text(62, y + (54 - line_height('button')) / 2, name, 'button', theme.accent if active else theme.text, width=self.rail - 76)
            self.rail_rows.append((y, 54))
            y += 62
        if self.status:
            for index, (text, color) in enumerate(self.status()):
                canvas.text(20, canvas.height - 96 + index * 24, text, 'small', getattr(theme, color), width=self.rail - 32)
        canvas.text(20, canvas.height - 40, self.version, 'tiny', theme.disabled, width=self.rail - 32)

    def draw_screen(self, canvas, screen, left):
        theme, x, w = canvas.theme, left + 40, canvas.width - left - 84
        canvas.text(x, 18, screen.kicker, 'tiny', theme.gold)
        title_x = x
        if len([s for s in self.stack if not s.modal]) > 1 or getattr(screen, 'folder', None):
            self.back_area = (x - 14, 30, 50, 60)
            canvas.icon('back', x - 8, 42, 30, theme.accent)
            title_x += 34
        canvas.text(title_x, 32, screen.title, 'title', width=w - (title_x - x))
        self.layout(canvas, screen, x, 100, w, canvas.height - 56)
        self.draw_hints(canvas, screen, x, canvas.height - 42, w)

    def draw_modal(self, canvas, screen):
        theme, w = canvas.theme, min(screen.width, canvas.width - 60)
        ui = Rows(self)
        screen.build(ui)
        need = 0
        for cells in ui.rows:
            total = sum(cell.weight for cell in cells)
            need += max(cell.height((w - 60 - 14 * (len(cells) - 1)) * cell.weight / total) for cell in cells) + 12
        h = min(canvas.height - 40, need + 100)
        x, y = (canvas.width - w) / 2, canvas.height - h - 24 if getattr(screen, 'bottom', False) else (canvas.height - h) / 2
        canvas.box(x, y, w, h, theme.background, theme.border, 2, 16)
        canvas.text(x + 30, y + 20, screen.title, 'heading', theme.gold, width=w - 60)
        self.layout(canvas, screen, x + 30, y + 72, w - 60, y + h - 18)
        if screen.hints and self.pad_seen:
            self.draw_hints(canvas, screen, x + 30, y + 24, w - 60, only=screen.hints)

    def draw_hints(self, canvas, screen, x, y, w, only=None):
        if not self.pad_seen and not only:
            return
        theme, right = canvas.theme, x + w
        hints = only or (*screen.hints, *((('LB RB', 'Sections'),) if self.tabs and len(self.stack) == 1 else ()), ('B', 'Back'), ('A', 'Select'))
        for button, label in reversed(hints):
            text = text_width(label, 'small')
            right -= text
            canvas.text(right, y, label, 'small', theme.muted)
            badge = 26 if button == 'menu' else text_width(button, 'tiny') + 16
            right -= badge + 8
            canvas.box(right, y + 1, badge, 22, None, theme.muted, 1.2, 11)
            if button == 'menu':
                canvas.icon('menu', right + 6, y + 5, 14, theme.muted)
            else:
                canvas.text(right, y + 2, button, 'tiny', theme.muted, 'center', badge)
            right -= 22

    # The loop
    def step(self, wait=250):
        """One round: input, finished work, timers, drawing."""
        now = time.monotonic()
        animated = self.visible and any(screen.busy for screen in self.stack)
        if self.held:
            wait = min(wait, max(1, (self.held[1] - now) * 1000))
        if self.scroll_speed or animated or self.gliding:
            wait = min(wait, 80 if animated and not self.scroll_speed and not self.gliding else 16)
        for event in self.sdl.events(1 if self.dirty and self.visible else wait):
            if self.watch(event):
                continue
            if event[0] == 'quit':
                self.closing()
            elif event[0] == 'window':
                self.dirty = True
            elif event[0] == 'text':
                if self.screen and self.screen.handle(event):
                    self.dirty = True
            elif event[0] in ('move', 'press', 'release', 'wheel'):
                if self.visible and self.screen and hasattr(self, 'canvas'):
                    if event[0] != 'move' or self.press_at:
                        self.dirty = True
                    self.pointer(event)
            else:
                action = self.actions(event)
                if action and self.visible:
                    self.act(action)
        moving = getattr(self.screen, 'moving', None)
        if moving and self.visible and moving():
            self.dirty = self.gliding = True
        else:
            self.gliding = False
        now = time.monotonic()
        if self.held and now >= self.held[1] and self.visible:
            self.act(self.held[0])
            self.held = (self.held[0], now + .09) if self.held else None
        if self.scroll_speed and self.screen and self.visible:
            self.screen.scroll = max(0, min(self.overflow, self.screen.scroll + self.scroll_speed * 34))
            self.dirty = True
        for task in [task for task in self.tasks if task.finished]:
            self.tasks.remove(task)
            self.dirty = True
            if task.done:
                task.done(task)
        while not self.calls.empty():
            self.calls.get()()
            self.dirty = True
        if now >= getattr(self, 'next_poll', 0):
            self.next_poll = now + .25
            self.tick()
            for screen in list(self.stack):
                if screen.poll():
                    self.dirty = True
            if self.toast_text and now > self.toast_until:
                self.dirty = True
        if (self.dirty or animated) and self.visible:
            self.draw()

    def watch(self, event):
        """A first look at every event, also while the window is hidden. True keeps it from the screens."""
        return False

    def tick(self):
        pass

    def occasion(self, tabs, theme, brand):
        """Put other sections into the window. Returns what return_to() needs to bring the present ones back."""
        before = (self.tabs, self.tab, self.stack, self.theme, self.brand, self.rail_focus)
        self.tabs, self.theme, self.brand = list(tabs), theme, brand
        return before

    def return_to(self, before):
        self.tabs, self.tab, self.stack, self.theme, self.brand, self.rail_focus = before
        self.dirty = True

    def closing(self):
        self.quit()

    def run(self):
        while self.running:
            self.step()
        return self.code
