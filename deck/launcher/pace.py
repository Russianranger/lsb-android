"""The running game's frame rate: what it does now, and a change that takes effect at once.

The other side is windows/frame-rate.c. FrameRateControl.java reads and writes the same shared file on Android.
"""
import mmap
import struct

from . import store

FILE = store.GAME / 'session/frame-rate.bin'
SIZE, CHOICES = 45240, ('30', '60', 'auto')
MODE, STATE, UNAVAILABLE, TARGET, HOLD, WINDOWS, WINDOW, WINDOW_BYTES, KEPT, PACING = 16, 40, 44, 48, 52, 64, 1208, 12, 3600, 16


def number(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


def read():
    try:
        data = FILE.read_bytes()
    except OSError:
        return None
    return data if len(data) == SIZE else None


def live(data):
    return data is not None and bool(number(data, STATE) & PACING) and not number(data, UNAVAILABLE)


def current(data):
    mode = number(data, MODE) if data else 0
    return CHOICES[mode] if mode < len(CHOICES) else CHOICES[0]


def choose(choice):
    if not live(read()):
        return False
    with open(FILE, 'r+b') as file, mmap.mmap(file.fileno(), SIZE) as shared:
        struct.pack_into('<I', shared, MODE, CHOICES.index(choice))
    return True


def describe(data):
    if data is None:
        return 'The game keeps its own timing in this session.'
    if number(data, UNAVAILABLE):
        return 'This client version is not supported yet, so the game keeps its own 30 FPS.'
    windows = number(data, WINDOWS)
    if not live(data) or not windows:
        return 'Waiting for the game’s first frames.'
    span, work, _, frames = struct.unpack_from('<3HB', data, WINDOW + (windows - 1) % KEPT * WINDOW_BYTES)
    now = f'{frames * 1000 / span if span else 0:.0f} FPS now, with {work / 100:.1f} ms of work per frame.'
    if number(data, TARGET):
        return now
    return now + {2: ' The title and character screens stay at 30.', 3: ' 60 was out of reach here; it is tried again shortly.'}.get(number(data, HOLD), '')
