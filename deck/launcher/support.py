"""Logs, reports, copies, and the button that opens the companion panels over the game."""
import collections
import ctypes
import gzip
import json
import os
from pathlib import Path
import threading
import time
import zipfile

from . import store

# The first is free in the game: LSB writes a controller layout that leaves RB alone (FFXI's default is a screenshot).
CHORDS = [('rb', 'RB'), ('view+menu', 'View and Menu together'), ('l3+r3', 'Both sticks pressed'), ('off', 'F12 only')]


def chord_name(chord):
    return dict(CHORDS).get(chord, 'F12') if chord != 'off' else 'F12'


def chord_buttons(chord):
    return frozenset() if chord == 'off' else frozenset(chord.split('+'))


def tail(path, lines):
    try:
        with open(path, 'rb') as stream:
            stream.seek(0, os.SEEK_END)
            stream.seek(max(0, stream.tell() - 200000))
            return list(collections.deque(stream.read().decode('utf-8', 'replace').splitlines(), lines))
    except OSError as error:
        return [str(error)]


def copy(source, target, report):
    total, done = os.path.getsize(source), 0
    pending = Path(target).with_name(Path(target).name + '.part')
    try:
        with open(source, 'rb') as incoming, open(pending, 'wb') as outgoing:
            while block := incoming.read(1 << 20):
                outgoing.write(block)
                done += len(block)
                report('Copying', done / max(1, total))
            outgoing.flush()
            os.fsync(outgoing.fileno())
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)


def unpack_sql(source, target, report):
    """A database file as it comes from a backup, plain or compressed."""
    with open(source, 'rb') as stream:
        packed = stream.read(2) == b'\x1f\x8b'
    total, done = os.path.getsize(source), 0
    pending = Path(target).with_name(Path(target).name + '.part')
    try:
        with open(source, 'rb') as raw, open(pending, 'wb') as outgoing:
            incoming = gzip.GzipFile(fileobj=raw) if packed else raw
            while block := incoming.read(1 << 20):
                outgoing.write(block)
                done += len(block)
                if done > 16 << 30:
                    raise ValueError('This file is too large for a world')
                report('Reading the world', min(1, raw.tell() / max(1, total)))
        if not is_world(pending):
            raise ValueError('This is not a database of a world')
        pending.replace(target)
    except EOFError:
        raise ValueError('The file is damaged or incomplete') from None
    finally:
        pending.unlink(missing_ok=True)


def is_world(path):
    """Does this dump make LandSandBoat's account table?"""
    kept = b''
    with open(path, 'rb') as stream:
        while block := stream.read(1 << 20):
            if b'CREATE TABLE `accounts`' in kept + block:
                return True
            kept = block[-64:]
    return False


def report(app, progress):
    """One ZIP for finding out what went wrong. No password, no game files, no database."""
    folder = store.DATA / 'reports'
    folder.mkdir(exist_ok=True)
    for old in sorted(folder.glob('LSB-report-*.zip'))[:-4]:
        old.unlink()
    target = folder / time.strftime('LSB-report-%Y-%m-%d-%H%M%S.zip')
    settings = {key: value for key, value in app.settings.values.items() if key not in ('account', 'password')}
    facts = {key: value for key, value in store.read(store.GAME / 'client.json').items() if key != 'key_files'}
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('summary.json', json.dumps(dict(version=app.version, settings=settings, game=facts, free_bytes=store.free_space(),
                         world={key: value for key, value in store.read(store.STATE / 'generations' / store.read(store.STATE / 'active.json').get('current', '-') / 'deployment.json').items() if key != 'build'}), indent=2, default=str))
        for name, source in (('launcher', store.LAUNCHER / 'logs'), ('world', store.WORLD / 'logs'), ('world-run', store.WORLD / 'run'), ('game', store.GAME / 'logs'), ('game-session', store.GAME / 'session'), ('launcher-run', store.LAUNCHER / 'run')):
            for path in sorted(source.glob('*')):
                if not path.is_file() or path.suffix not in ('.log', '.json', '.txt') or 'credentials' in path.name:
                    continue
                progress('Collecting ' + path.name, None)
                data = path.read_bytes()
                if len(data) > 4 << 20:   # the beginning tells how it was set up, the end how it went
                    data = data[:1 << 20] + b'\n... shortened ...\n' + data[-(3 << 20):]
                password = app.settings['password'].encode()
                if len(password) > 3:
                    data = data.replace(password, b'(password)')
                archive.writestr(f'{name}/{path.name}', data)
    return os.path.join(os.environ.get('LSB_HOME', ''), 'data/reports', target.name)


# --- Keys for the game -----------------------------------------------------------------------------------------------
KEYSYMS = {'Escape': 0xff1b, 'Return': 0xff0d, 'Control_L': 0xffe3, **{f'F{number}': 0xffbd + number for number in range(1, 13)}}


def press_keys(kind, value):
    """One shortcut, as if typed: kind is control, key or text. Goes to the window that has the keyboard."""
    x11, test = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXtst.so.6')
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XKeysymToKeycode.argtypes, x11.XKeysymToKeycode.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_ubyte
    x11.XFlush.argtypes = x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    test.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    display = x11.XOpenDisplay(None)
    if not display:
        return

    def key(name, down):
        test.XTestFakeKeyEvent(display, x11.XKeysymToKeycode(display, KEYSYMS.get(name) or ord(name)), down, 0)
        x11.XFlush(display)
    # Escape closes an open chat line first. The game looks at the keyboard once per frame, so each key stays down a moment.
    taps = ['Escape', *value, 'Return'] if kind == 'text' else [value]
    try:
        if kind == 'control':
            key('Control_L', 1)
            time.sleep(.04)
        for tap in taps:
            key(tap, 1)
            time.sleep(.05)
            key(tap, 0)
            time.sleep(.05)
    finally:
        if kind == 'control':
            key('Control_L', 0)
        x11.XCloseDisplay(display)


# --- F12 anywhere ----------------------------------------------------------------------------------------------------
def watch_hotkey(app):
    """Hear F12 also while the game's window has the keyboard. Without it, the controller button still works."""
    try:
        x11 = ctypes.CDLL('libX11.so.6')
    except OSError:
        return
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes, x11.XDefaultRootWindow.restype = [ctypes.c_void_p], ctypes.c_ulong
    x11.XKeysymToKeycode.argtypes, x11.XKeysymToKeycode.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_ubyte
    x11.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda display, error: 0)
    watch_hotkey.handler = handler   # another program may own the key already; that is no reason to end
    x11.XSetErrorHandler(handler)
    display = x11.XOpenDisplay(None)
    if not display:
        return
    code = x11.XKeysymToKeycode(display, 0xffc9)
    x11.XGrabKey(display, code, 1 << 15, x11.XDefaultRootWindow(display), 1, 1, 1)

    def listen():
        event = ctypes.create_string_buffer(192)
        while True:
            x11.XNextEvent(display, event)
            if ctypes.cast(event, ctypes.POINTER(ctypes.c_int))[0] == 2:   # KeyPress
                app.later(app.toggle_panels)
    threading.Thread(target=listen, daemon=True).start()
