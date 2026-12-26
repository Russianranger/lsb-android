"""A virtual controller like the one that Steam Input makes for a game. Needs write access to /dev/uinput."""
import fcntl
import os
import struct
import time

SET_EVENTS, SET_KEYS, SET_AXES, CREATE, DESTROY = 0x40045564, 0x40045565, 0x40045567, 0x5501, 0x5502
SYNC, KEY, AXIS = 0, 1, 3
BUTTONS = {'a': 0x130, 'b': 0x131, 'x': 0x133, 'y': 0x134, 'lb': 0x136, 'rb': 0x137, 'view': 0x13a, 'menu': 0x13b, 'guide': 0x13c, 'l3': 0x13d, 'r3': 0x13e}
STICKS, TRIGGERS, HATS = (0, 1, 3, 4), (2, 5), (0x10, 0x11)
CROSS = {'left': (0x10, -1), 'right': (0x10, 1), 'up': (0x11, -1), 'down': (0x11, 1)}


class Pad:
    def __init__(self):
        self.device = os.open('/dev/uinput', os.O_WRONLY | os.O_NONBLOCK)
        for kind in (KEY, AXIS):
            fcntl.ioctl(self.device, SET_EVENTS, kind)
        for code in BUTTONS.values():
            fcntl.ioctl(self.device, SET_KEYS, code)
        high, low = [0] * 64, [0] * 64
        for axes, bottom, top in ((STICKS, -32768, 32767), (TRIGGERS, 0, 255), (HATS, -1, 1)):
            for axis in axes:
                fcntl.ioctl(self.device, SET_AXES, axis)
                low[axis], high[axis] = bottom, top
        os.write(self.device, struct.pack('80sHHHHI64i64i64i64i', b'Microsoft X-Box 360 pad 0', 3, 0x28de, 0x11ff, 1, 0, *high, *low, *[0] * 128))
        fcntl.ioctl(self.device, CREATE)

    def send(self, kind, code, value):
        os.write(self.device, struct.pack('qqHHi', 0, 0, kind, code, value) + struct.pack('qqHHi', 0, 0, SYNC, 0, 0))

    def tap(self, name, seconds=.08):
        kind, (code, value) = (AXIS, CROSS[name]) if name in CROSS else (KEY, (BUTTONS[name], 1))
        self.send(kind, code, value)
        time.sleep(seconds)
        self.send(kind, code, 0)
        time.sleep(.08)

    def close(self):
        fcntl.ioctl(self.device, DESTROY)
        os.close(self.device)
