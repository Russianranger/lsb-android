"""The part of SDL2 that the launcher uses: one window that shows a Cairo picture, and its input events."""
import ctypes
from ctypes import c_char_p, c_int, c_uint32, c_void_p
import os
import struct
import time

QUIT, WINDOW, KEY_DOWN, TEXT = 0x100, 0x200, 0x300, 0x303
MOUSE_MOVE, MOUSE_DOWN, MOUSE_UP, MOUSE_WHEEL = 0x400, 0x401, 0x402, 0x403
PAD_AXIS, PAD_DOWN, PAD_UP, PAD_ADDED, PAD_REMOVED = 0x650, 0x651, 0x652, 0x653, 0x654
INIT_VIDEO, INIT_PADS = 0x20, 0x2000
WINDOW_FULLSCREEN_DESKTOP, WINDOW_HIDDEN, WINDOW_RESIZABLE, WINDOW_MAXIMIZED = 0x1001, 0x8, 0x20, 0x80
CENTERED = 0x2FFF0000
PAD_BUTTONS = ['a', 'b', 'x', 'y', 'view', 'guide', 'menu', 'l3', 'r3', 'lb', 'rb', 'up', 'down', 'left', 'right',
               'misc', 'r4', 'l4', 'r5', 'l5', 'touchpad']
PAD_AXES = ['lx', 'ly', 'rx', 'ry', 'lt', 'rt']


class Surface(ctypes.Structure):
    _fields_ = [('flags', c_uint32), ('format', c_void_p), ('w', c_int), ('h', c_int), ('pitch', c_int), ('pixels', c_void_p)]


class SDL:
    def __init__(self):
        lib = self.lib = ctypes.CDLL('libSDL2-2.0.so.0')
        for name, result, arguments in (
                ('SDL_Init', c_int, [c_uint32]), ('SDL_GetError', c_char_p, []), ('SDL_SetHint', c_int, [c_char_p, c_char_p]),
                ('SDL_CreateWindow', c_void_p, [c_char_p, c_int, c_int, c_int, c_int, c_uint32]),
                ('SDL_GetWindowSurface', ctypes.POINTER(Surface), [c_void_p]), ('SDL_UpdateWindowSurface', c_int, [c_void_p]),
                ('SDL_GetWindowSize', None, [c_void_p, ctypes.POINTER(c_int), ctypes.POINTER(c_int)]),
                ('SDL_ShowWindow', None, [c_void_p]), ('SDL_HideWindow', None, [c_void_p]), ('SDL_RaiseWindow', None, [c_void_p]),
                ('SDL_DestroyWindow', None, [c_void_p]), ('SDL_SetWindowTitle', None, [c_void_p, c_char_p]),
                ('SDL_GetDisplayUsableBounds', c_int, [c_int, ctypes.POINTER(c_int * 4)]), ('SDL_SetWindowMinimumSize', None, [c_void_p, c_int, c_int]),
                ('SDL_WaitEventTimeout', c_int, [c_void_p, c_int]), ('SDL_PollEvent', c_int, [c_void_p]),
                ('SDL_GameControllerOpen', c_void_p, [c_int]), ('SDL_GameControllerClose', None, [c_void_p]),
                ('SDL_GameControllerFromInstanceID', c_void_p, [c_int]), ('SDL_NumJoysticks', c_int, []), ('SDL_StartTextInput', None, []),
                ('SDL_ShowCursor', c_int, [c_int]), ('SDL_Quit', None, []), ('SDL_GetTicks', c_uint32, [])):
            function = getattr(lib, name)
            function.restype, function.argtypes = result, arguments
        os.environ.setdefault('SDL_VIDEODRIVER', 'x11')
        for hint, value in (('SDL_VIDEO_X11_WMCLASS', 'lsb'), ('SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS', '1'),
                            ('SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR', '0'), ('SDL_VIDEO_ALLOW_SCREENSAVER', '1'), ('SDL_ENABLE_SCREEN_KEYBOARD', '0')):
            lib.SDL_SetHint(hint.encode(), value.encode())
        if lib.SDL_Init(INIT_VIDEO):
            raise RuntimeError('No display: ' + lib.SDL_GetError().decode())
        # A launcher without a controller is still useful, so this part may fail.
        self.pads = lib.SDL_Init(INIT_PADS) == 0
        self.buffer = ctypes.create_string_buffer(64)
        self.pad_axes = {}

    def window(self, title, width, height, fullscreen=False, hidden=False):
        flags = (WINDOW_FULLSCREEN_DESKTOP if fullscreen else WINDOW_RESIZABLE) | (WINDOW_HIDDEN if hidden else 0)
        room = (c_int * 4)()
        if not fullscreen and self.lib.SDL_GetDisplayUsableBounds(0, ctypes.byref(room)) == 0 and (room[2] < width + 20 or room[3] < height + 40):
            flags |= WINDOW_MAXIMIZED   # the Deck's own screen, with a panel and a title bar
            width, height = max(640, room[2] - 20), max(400, room[3] - 60)
        handle = self.lib.SDL_CreateWindow(title.encode(), CENTERED, CENTERED, width, height, flags)
        if not handle:
            raise RuntimeError('No window: ' + self.lib.SDL_GetError().decode())
        if not fullscreen:
            self.lib.SDL_SetWindowMinimumSize(handle, 640, 400)
        self.lib.SDL_StartTextInput()
        return Window(self, handle)

    def events(self, timeout, nap=.012):
        """Wait up to timeout milliseconds, then return everything that is there as plain tuples.

        As soon as there is a controller, SDL's own waiting looks for events a thousand times a second. That would cost
        battery for as long as the game runs. The kernel keeps every press until it is read, so looking less often is enough."""
        found = []
        if self.pads and self.lib.SDL_NumJoysticks() > 0:
            end = time.monotonic() + timeout / 1000
            while not (ready := self.lib.SDL_PollEvent(self.buffer)) and (left := end - time.monotonic()) > 0:
                time.sleep(min(nap, left))
        else:
            ready = self.lib.SDL_WaitEventTimeout(self.buffer, max(0, int(timeout)))
        while ready:
            event = self.decode(self.buffer.raw)
            if event:
                found.append(event)
            ready = self.lib.SDL_PollEvent(self.buffer)
        return found

    def decode(self, raw):
        kind = struct.unpack_from('<I', raw)[0]
        if kind == QUIT:
            return ('quit',)
        if kind == WINDOW:
            return ('window', raw[12])
        if kind == KEY_DOWN:
            code, modifiers = struct.unpack_from('<iH', raw, 20)
            return ('key', code, modifiers, raw[13])
        if kind == TEXT:
            return ('text', raw[12:44].split(b'\0')[0].decode('utf-8', 'ignore'))
        if kind == MOUSE_MOVE:
            return ('move', *struct.unpack_from('<ii', raw, 20))
        if kind in (MOUSE_DOWN, MOUSE_UP):
            return ('press' if kind == MOUSE_DOWN else 'release', raw[16], *struct.unpack_from('<ii', raw, 20))
        if kind == MOUSE_WHEEL:
            return ('wheel', struct.unpack_from('<i', raw, 20)[0])
        if kind == PAD_ADDED:
            self.lib.SDL_GameControllerOpen(struct.unpack_from('<i', raw, 8)[0])
        elif kind == PAD_REMOVED:
            pad = self.lib.SDL_GameControllerFromInstanceID(struct.unpack_from('<i', raw, 8)[0])
            if pad:
                self.lib.SDL_GameControllerClose(pad)
        elif kind in (PAD_DOWN, PAD_UP) and raw[12] < len(PAD_BUTTONS):
            return ('pad' if kind == PAD_DOWN else 'pad-up', PAD_BUTTONS[raw[12]])
        elif kind == PAD_AXIS and raw[12] < len(PAD_AXES):
            return ('axis', PAD_AXES[raw[12]], struct.unpack_from('<h', raw, 16)[0] / 32767)
        return None


class Window:
    def __init__(self, sdl, handle):
        self.sdl, self.lib, self.handle = sdl, sdl.lib, handle

    def size(self):
        width, height = c_int(), c_int()
        self.lib.SDL_GetWindowSize(self.handle, ctypes.byref(width), ctypes.byref(height))
        return max(1, width.value), max(1, height.value)

    def show_picture(self, picture):
        """Copy a Cairo RGB24 picture of the window's size to the screen. No graphics driver is involved."""
        surface = self.lib.SDL_GetWindowSurface(self.handle)
        if not surface or not surface.contents.pixels:
            return False
        target, data = surface.contents, picture.get_data()
        source = ctypes.addressof(ctypes.c_char.from_buffer(data))
        stride, height = picture.get_stride(), min(picture.get_height(), target.h)
        if stride == target.pitch:
            ctypes.memmove(target.pixels, source, stride * height)
        else:
            row = min(stride, target.pitch)
            for y in range(height):
                ctypes.memmove(target.pixels + y * target.pitch, source + y * stride, row)
        return self.lib.SDL_UpdateWindowSurface(self.handle) == 0

    def show(self):
        self.lib.SDL_ShowWindow(self.handle)
        self.lib.SDL_RaiseWindow(self.handle)

    def hide(self):
        self.lib.SDL_HideWindow(self.handle)

    def close(self):
        self.lib.SDL_DestroyWindow(self.handle)
