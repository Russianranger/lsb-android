"""Drawing with Cairo: the app's colours, text, frames and small line icons, in units of a 1280x800 screen."""
from functools import lru_cache
import math

import cairo


def rgb(value):
    return tuple((value >> shift & 255) / 255 for shift in (16, 8, 0))


class Theme:
    """The launcher's look on Android (LauncherChrome.java)."""
    background, rail, surface, border = 0x111e2c, 0x101c27, 0x1a2b3a, 0x344b5b
    accent, gold, text, muted, alert = 0x92e0dc, 0xe3c79a, 0xedf1ed, 0xafc1cf, 0xffaaa7
    selected, selected_border, primary, primary_text = 0x233b49, 0x50777e, 0x92e0dc, 0x0d2027
    disabled = 0x6d7f8c
    gradient = None


class PanelTheme(Theme):
    """The companion panels' look, like the game's own menus (CompanionStyle.java)."""
    background, rail, surface, border = 0x050b1e, 0x060f2f, 0x122656, 0x536fa4
    accent, gold, text, muted, alert = 0x98dcff, 0xffdf96, 0xf0f4ff, 0xb6c7ed, 0xffaaa7
    selected, selected_border, primary, primary_text = 0x213f79, 0xffdf96, 0x345996, 0xf0f4ff
    disabled = 0x8695b4
    gradient = ((0x1c346b, 0x122656, 0x0c193f), (0x345996, 0x213f79, 0x142e60))


FONTS = {   # family, weight, size
    'body': ('Noto Sans', False, 21), 'strong': ('Noto Sans SemiBold', False, 21), 'small': ('Noto Sans', False, 17),
    'tiny': ('Noto Sans SemiBold', False, 14), 'button': ('Noto Sans Medium', False, 22), 'big': ('Noto Sans SemiBold', False, 30),
    'title': ('Noto Serif', False, 36), 'heading': ('Noto Serif', True, 25), 'brand': ('Noto Serif', True, 32),
    'key': ('Noto Sans Medium', False, 26), 'mono': ('DejaVu Sans Mono', False, 17),
}

_measure = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
_options = cairo.FontOptions()
_options.set_hint_metrics(cairo.HINT_METRICS_OFF)
_options.set_antialias(cairo.ANTIALIAS_GRAY)
_measure.set_font_options(_options)


def _select(context, font):
    family, bold, size = FONTS[font]
    context.select_font_face(family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    context.set_font_size(size)


@lru_cache(4096)
def text_width(text, font='body'):
    _select(_measure, font)
    return _measure.text_extents(text).x_advance


@lru_cache(64)
def line_height(font='body'):
    return round(FONTS[font][2] * 1.36)


@lru_cache(1024)
def wrap(text, font, width):
    """Lines that fit the width. Words longer than a line are cut."""
    lines = []
    for paragraph in str(text).split('\n'):
        line = ''
        for word in paragraph.split(' '):
            joined = line + ' ' + word if line else word
            if text_width(joined, font) <= width:
                line = joined
                continue
            if line:
                lines.append(line)
            while text_width(word, font) > width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and text_width(word[:cut], font) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return tuple(lines)


def shorten(text, font, width):
    if text_width(text, font) <= width:
        return text
    while text and text_width(text + '…', font) > width:
        text = text[:-1]
    return text.rstrip() + '…'


class Canvas:
    def __init__(self, width, height, theme=Theme):
        self.picture = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
        self.context = cairo.Context(self.picture)
        self.scale = min(width / 1280, height / 800)
        self.width, self.height = width / self.scale, height / self.scale
        self.context.scale(self.scale, self.scale)
        self.context.set_font_options(_options)
        self.theme = theme

    def color(self, value, alpha=1.0):
        self.context.set_source_rgba(*rgb(value), alpha)

    def fill(self, x, y, w, h, color, alpha=1.0):
        self.color(color, alpha)
        self.context.rectangle(x, y, w, h)
        self.context.fill()

    def path(self, x, y, w, h, r):
        c, r = self.context, min(r, w / 2, h / 2)
        c.new_sub_path()
        c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        c.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
        c.close_path()

    def box(self, x, y, w, h, color=None, stroke=None, line=1.5, r=10, alpha=1.0, gradient=None):
        c = self.context
        if gradient:
            source = cairo.LinearGradient(0, y, 0, y + h)
            for index, value in enumerate(gradient):
                source.add_color_stop_rgb(index / (len(gradient) - 1), *rgb(value))
            self.path(x, y, w, h, r)
            c.set_source(source)
            c.fill()
        elif color is not None:
            self.path(x, y, w, h, r)
            self.color(color, alpha)
            c.fill()
        if stroke is not None:
            self.path(x + line / 2, y + line / 2, w - line, h - line, r - line / 2)
            self.color(stroke)
            c.set_line_width(line)
            c.stroke()

    def text(self, x, y, text, font='body', color=None, align='left', width=None, alpha=1.0):
        """Draw one line. y is the top of a line of this font."""
        if width is not None:
            text = shorten(text, font, width)
        _select(self.context, font)
        size = FONTS[font][2]
        if align != 'left':
            space = (width or 0) - text_width(text, font)
            x += space if align == 'right' else space / 2
        self.color(self.theme.text if color is None else color, alpha)
        self.context.move_to(x, y + (line_height(font) + size * .72) / 2)
        self.context.show_text(text)

    def paragraph(self, x, y, width, text, font='body', color=None, align='left'):
        for line in wrap(text, font, width):
            self.text(x, y, line, font, color, align, width)
            y += line_height(font)
        return y

    def clip(self, x, y, w, h):
        self.context.save()
        self.context.rectangle(x, y, w, h)
        self.context.clip()

    def unclip(self):
        self.context.restore()

    def icon(self, name, x, y, size, color):
        c = self.context
        c.save()
        c.translate(x, y)
        c.scale(size / 24, size / 24)
        c.set_line_width(1.7)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        self.color(color)
        for shape in ICONS.get(name, ()):
            c.new_path()
            if shape[0] == 'line':
                for index in range(1, len(shape), 2):
                    (c.move_to if index == 1 else c.line_to)(shape[index], shape[index + 1])
            elif shape[0] == 'box':
                self.path(shape[1], shape[2], shape[3] - shape[1], shape[4] - shape[2], 2)
            elif shape[0] == 'circle':
                c.arc(shape[1], shape[2], shape[3], 0, 2 * math.pi)
            elif shape[0] == 'arc':
                c.arc(shape[1], shape[2], shape[3], math.radians(shape[4]), math.radians(shape[5]))
            c.stroke()
        c.restore()


ICONS = {   # drawn in a 24x24 field, after LauncherChrome.Glyph
    'play': [('line', 7, 4, 20, 12, 7, 20, 7, 4)],
    'game': [('box', 3, 3, 21, 16), ('line', 12, 16, 12, 21), ('line', 8, 21, 16, 21)],
    'world': [('box', 3, 3, 21, 10), ('box', 3, 14, 21, 21), ('line', 6, 6.5, 8, 6.5), ('line', 6, 17.5, 8, 17.5)],
    'settings': [('line', 3, 5, 6, 5), ('circle', 8, 5, 2), ('line', 10, 5, 21, 5), ('line', 3, 12, 14, 12), ('circle', 16, 12, 2),
                 ('line', 18, 12, 21, 12), ('line', 3, 19, 6, 19), ('circle', 8, 19, 2), ('line', 10, 19, 21, 19)],
    'tools': [('box', 3, 8, 21, 20), ('line', 8, 8, 8, 5, 16, 5, 16, 8), ('line', 3, 12, 10, 14, 14, 14, 21, 12)],
    'backups': [('box', 3, 4, 21, 9), ('line', 5, 9, 5, 20, 19, 20, 19, 9), ('line', 10, 13, 14, 13)],
    'folder': [('line', 3, 19, 3, 6, 9, 6, 11, 8, 21, 8, 21, 19, 3, 19)],
    'file': [('line', 6, 3, 15, 3, 19, 7, 19, 21, 6, 21, 6, 3), ('line', 15, 3, 15, 7, 19, 7)],
    'check': [('line', 4, 12.5, 9.5, 18, 20, 6.5)],
    'cross': [('line', 6, 6, 18, 18), ('line', 18, 6, 6, 18)],
    'warning': [('line', 12, 4, 21, 20, 3, 20, 12, 4), ('line', 12, 10, 12, 14.5), ('line', 12, 17.2, 12, 17.4)],
    'login': [('circle', 9, 7, 3), ('arc', 9, 18, 6, 180, 360), ('line', 14, 13, 21, 13, 18, 10), ('line', 21, 13, 18, 16)],
    'pad': [('line', 7, 6, 17, 6, 20, 9, 22, 17, 21, 19, 18, 18, 15, 15, 9, 15, 6, 18, 3, 19, 2, 17, 4, 9, 7, 6),
            ('line', 5.5, 10.5, 10, 10.5), ('line', 7.7, 8.3, 7.7, 12.7), ('circle', 16, 9.5, .5), ('circle', 18, 11.5, .5)],
    'back': [('line', 14, 5, 7, 12, 14, 19)], 'next': [('line', 10, 5, 17, 12, 10, 19)], 'up': [('line', 5, 15, 12, 8, 19, 15)], 'north': [('line', 12, 21, 12, 4), ('line', 6.5, 9.5, 12, 4, 17.5, 9.5)],
    'person': [('circle', 12, 8, 3.6), ('arc', 12, 20.5, 7, 188, 352)],
    'moon': [('arc', 12, 12, 8, 60, 300), ('arc', 17.5, 12, 8.8, 128, 232)],
    'map': [('line', 3, 6, 9, 4, 15, 6, 21, 4, 21, 18, 15, 20, 9, 18, 3, 20, 3, 6), ('line', 9, 4, 9, 18), ('line', 15, 6, 15, 20)],
    'bag': [('box', 4, 8, 20, 21), ('arc', 12, 8, 4, 180, 360)],
    'people': [('circle', 8, 8, 3), ('arc', 8, 19, 5.5, 185, 355), ('circle', 16.5, 9, 2.4), ('arc', 17, 18.5, 4.5, 240, 355)],
    'guild': [('line', 4, 20, 14, 10), ('line', 11, 7, 15, 3, 21, 9, 17, 13, 11, 7)],
    'update': [('arc', 12, 12, 8, 300, 200), ('line', 15.5, 1.8, 16.2, 5.2, 12.8, 6)],
    'diamond': [('line', 12, 3, 20, 12, 12, 21, 4, 12, 12, 3)], 'menu': [('line', 5, 7, 19, 7), ('line', 5, 12, 19, 12), ('line', 5, 17, 19, 17)],
    'download': [('line', 12, 3, 12, 15), ('line', 7, 10.5, 12, 15.5, 17, 10.5), ('line', 4, 20.5, 20, 20.5)],
}
