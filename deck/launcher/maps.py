"""The live map: the zone's walkable ground from the world's own navigation mesh, its floors, and the character on it.

A port of CompanionMapMesh.java, core/MapFloors.java and CompanionMap.java. East is right, north is up.
"""
from array import array
import math
from pathlib import Path
import re
import struct
import threading
import time

import cairo

from . import store, world
from .draw import rgb
from .panels import Panel
from .ui import Drawing

SEA, GROUND, EDGE, FADED, FADED_EDGE = 0x0a1429, 0x344e76, 0x91abc8, 0x16233f, 0x30425f
PIXELS, MAX_FILE = 1536, 24 << 20


class Floors:
    """Which heights belong together. Two surfaces four units apart in one place are different floors."""
    GRID, MAX_FLOORS, GAP, MERGE, SPREAD = 420, 12, 4.0, 2.0, 5.0

    def __init__(self, left, top, right, bottom):
        self.left, self.top = left, top
        self.cell = max(3.0, max(right - left, bottom - top) / self.GRID)
        self.width, self.height = int((right - left) / self.cell) + 1, int((bottom - top) / self.cell) + 1
        self.columns, self.heights, self.floor = {}, [], {}

    def put(self, x, y, level):
        if 0 <= x < self.width and 0 <= y < self.height:
            place = y * self.width + x
            stack = self.columns.get(place)
            if stack is None:
                self.columns[place] = [level]
                return
            for known in stack:
                if -self.MERGE <= known - level <= self.MERGE:
                    return
            stack.append(level)

    def add(self, ax, ay, ah, bx, by, bh, cx, cy, ch):
        left, top, cell = self.left, self.top, self.cell
        area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        filled = False
        if abs(area) > .0001:
            x0, x1 = int((min(ax, bx, cx) - left) / cell), int((max(ax, bx, cx) - left) / cell)
            y0, y1 = int((min(ay, by, cy) - top) / cell), int((max(ay, by, cy) - top) / cell)
            for y in range(y0, y1 + 1):
                py = top + (y + .5) * cell - ay
                for x in range(x0, x1 + 1):
                    px = left + (x + .5) * cell - ax
                    b = (px * (cy - ay) - (cx - ax) * py) / area
                    if b < 0:
                        continue
                    c = ((bx - ax) * py - px * (by - ay)) / area
                    if c < 0 or b + c > 1:
                        continue
                    self.put(x, y, ah + b * (bh - ah) + c * (ch - ah))
                    filled = True
        if not filled:   # a sliver between two sample points still carries stairs and narrow walks
            self.put(int(((ax + bx + cx) / 3 - left) / cell), int(((ay + by + cy) / 3 - top) / cell), (ah + bh + ch) / 3)

    def finish(self):
        """Group the heights. A zone with less than two real floors is shown as a whole."""
        covered = len(self.columns)
        stacked = sum(1 for stack in self.columns.values() if len(stack) > 1 and max(stack) - min(stack) >= self.GAP)
        if not covered or stacked < 25 or stacked < covered * .04:
            return
        free = {(place, index): level for place, stack in self.columns.items() for index, level in enumerate(stack)}
        least, found = max(30, covered // 50), []
        while free and len(found) < self.MAX_FLOORS:
            low, high = min(free.values()), max(free.values())
            bins = [0] * min(4000, int(high - low + 1))
            for level in free.values():
                bins[min(len(bins) - 1, int(level - low))] += 1
            sums = [sum(bins[max(0, i - 2):i + 3]) for i in range(len(bins))]
            seed, chosen = low + sums.index(max(sums)) + .5, {}
            for (place, index), level in free.items():
                away = abs(level - seed)
                if away <= self.SPREAD and (place not in chosen or away < chosen[place][1]):
                    chosen[place] = (index, away)
            if not chosen:
                break
            members = [(place, index) for place, (index, _) in chosen.items()]
            if len(members) >= least:   # smaller ones stay visible as ground outside every floor
                found.append((sum(free[member] for member in members) / len(members), members))
            for member in members:
                del free[member]
        if len(found) < 2:
            return
        found.sort(key=lambda entry: -entry[0])   # from the top down, the way a building is read
        self.heights = [height for height, _ in found]
        self.floor = {member: number for number, (_, members) in enumerate(found) for member in members}

    def count(self):
        return max(1, len(self.heights))

    def at(self, x, y, level):
        """The floor under a point, or -1 where none is known within reach."""
        column, row, best, distance = int((x - self.left) / self.cell), int((y - self.top) / self.cell), -1, 8.0
        for radius in range(3):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    cx, cy = column + dx, row + dy
                    if max(abs(dx), abs(dy)) != radius or not (0 <= cx < self.width and 0 <= cy < self.height):
                        continue
                    place = cy * self.width + cx
                    for index, known in enumerate(self.columns.get(place, ())):
                        number = self.floor.get((place, index), -1)
                        if number >= 0 and abs(known - level) < distance:
                            best, distance = number, abs(known - level)
            if best >= 0:
                break
        return best

    def follow(self, current, x, y, level):
        """The present floor stays while it is close by, so a ramp cannot flip the map back and forth."""
        if current >= 0:
            column, row = int((x - self.left) / self.cell), int((y - self.top) / self.cell)
            for cy in range(max(0, row - 1), min(self.height - 1, row + 1) + 1):
                for cx in range(max(0, column - 1), min(self.width - 1, column + 1) + 1):
                    place = cy * self.width + cx
                    for index, known in enumerate(self.columns.get(place, ())):
                        if self.floor.get((place, index), -1) == current and abs(known - level) <= 3:
                            return current
        following = self.at(x, y, level)
        return current if following < 0 else following


def need(valid):
    if not valid:
        raise ValueError('Unsupported navigation data')


class Zone:
    """One zone's mesh as a picture. Built once, in a worker thread."""
    def __init__(self, path):
        data = Path(path).read_bytes()
        need(40 <= len(data) <= MAX_FILE)
        magic, version, count = struct.unpack_from('<III', data)
        need(magic == 0x4d534554 and version == 1 and 0 < count <= 65536)
        self.tiles, offset, boxes = [], 40, []
        for _ in range(count):
            need(offset <= len(data) - 108)
            size, header = struct.unpack_from('<I', data, offset + 4)[0], offset + 8
            need(100 <= size <= len(data) - header and struct.unpack_from('<II', data, header) == (0x444e4156, 7))
            polygons, vertices = struct.unpack_from('<II', data, header + 24)
            need(0 < polygons <= 65535 and 0 < vertices <= 65535 and 100 + vertices * 12 + polygons * 32 <= size)
            left, _, top, right, _, bottom = struct.unpack_from('<6f', data, header + 72)
            need(-100000 <= left < right <= 100000 and -100000 <= top < bottom <= 100000)
            points = array('f', data[header + 100:header + 100 + vertices * 12])
            shapes = []
            start = header + 100 + vertices * 12
            for values in struct.iter_unpack('<4x6H6HHBB', data[start:start + polygons * 32]):
                flags, corners, kind = values[12], values[13], values[14] & 0xc0
                if not flags or flags & 0x10 or kind:
                    continue   # disabled, or a link that is no ground
                need(3 <= corners <= 6)
                shapes.append((tuple((points[v * 3], points[v * 3 + 2], points[v * 3 + 1]) for v in values[:corners]), values[6:6 + corners]))
            self.tiles.append(shapes)
            boxes.append((left, top, right, bottom))
            offset = header + size
        need(offset == len(data) and any(self.tiles))
        self.left, self.top = min(box[0] for box in boxes), min(box[1] for box in boxes)
        self.right, self.bottom = max(box[2] for box in boxes), max(box[3] for box in boxes)
        self.floors = Floors(self.left, self.top, self.right, self.bottom)
        for shapes in self.tiles:
            for corners, _ in shapes:
                (ax, ay, ah), before = corners[0], corners[1]
                for corner in corners[2:]:
                    self.floors.add(ax, ay, ah, *before, *corner)
                    before = corner
        self.floors.finish()
        self.pictures = {-2: self.draw(-2)}

    def draw(self, floor):
        """With floor -2 everything is bright. Otherwise the floor is drawn last over the faded rest."""
        scale = PIXELS / max(self.right - self.left, self.bottom - self.top)
        picture = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, round((self.right - self.left) * scale)), max(1, round((self.bottom - self.top) * scale)))
        c = cairo.Context(picture)
        c.set_source_rgb(*rgb(SEA))
        c.paint()
        c.scale(scale, scale)
        c.translate(-self.left, -self.top)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        for bright in (False, True) if floor >= 0 else (True,):
            for shapes in self.tiles:
                borders, any_ground = [], False
                for corners, neighbours in shapes:
                    if floor >= 0:
                        n = len(corners)
                        middle = [sum(corner[axis] for corner in corners) / n for axis in range(3)]
                        if (self.floors.at(*middle) == floor) != bright:
                            continue
                    any_ground = True
                    c.move_to(corners[0][0], corners[0][1])
                    for corner in corners[1:]:
                        c.line_to(corner[0], corner[1])
                    c.close_path()
                    for index, neighbour in enumerate(neighbours):
                        if not neighbour:   # only outer edges; links between tiles must not draw a grid
                            borders.append((corners[index], corners[(index + 1) % len(corners)]))
                if not any_ground:
                    continue
                c.set_source_rgb(*rgb(GROUND if bright else FADED))
                c.set_line_width(.5 / scale)
                c.fill_preserve()
                c.stroke()
                for first, second in borders:
                    c.move_to(first[0], first[1])
                    c.line_to(second[0], second[1])
                c.set_source_rgb(*rgb(EDGE if bright else FADED_EDGE))
                c.set_line_width(1.3 / scale)
                c.stroke()
        picture.flush()
        return picture


class Map(Panel):
    name = 'Map'
    AUTO, ALL = -1, -2

    def __init__(self):
        super().__init__()
        self.identity, self.zone, self.place, self.track, self.loading = '', None, None, [], False
        self.center, self.scale, self.following, self.fitted = (0.0, 0.0), 0.0, True, False
        self.choice, self.current, self.area, self.next_ask = self.AUTO, -1, (900, 540), 0
        self.pan, self.zooming = [0.0, 0.0], 0.0
        self.hints = (('LT RT', 'Zoom'), ('R', 'Move'))

    def opened(self):
        self.reset('Map')
        self.message('Waiting for your character…')

    def poll(self):
        if self.waiting or time.monotonic() < self.next_ask:
            return False
        self.next_ask = time.monotonic() + 10
        if not self.extended():
            self.clear('Enter your world to see the live map.')
            self.next_ask = time.monotonic() + 3
            return True
        self.send('map', '', {}, self.answered, quiet=True)
        return False

    def answered(self, reply, error):
        data = (reply or {}).get('map') if reply and reply.get('ok') else None
        self.next_ask = time.monotonic() + (.9 if data else 2.2)
        try:
            zone, x, y, level, rotation = data['zone'], float(data['x']), -float(data['z']), -float(data.get('y', 0)), int(data['rotation'])
            if not zone or not 0 <= rotation <= 255 or not (abs(x) < 100000 and abs(y) < 100000):
                raise ValueError
        except (TypeError, KeyError, ValueError):
            return self.clear(error or (reply or {}).get('message') or 'Waiting for your character…')
        identity = f"{data.get('character')}/{zone}"
        if identity != self.identity:
            self.clear('')
            self.identity, self.loading = identity, True
            self.reset(world.zone(zone))
            self.load(zone)
        if self.place == (x, y, level, rotation):
            return
        self.place = (x, y, level, rotation)
        if not self.track or math.dist(self.track[-1], (x, y)) > .5:
            self.track = self.track[-119:] + [(x, y)]
        if not self.scale:
            self.scale = self.close_up()
        if self.following:
            self.center = (x, y)
        elif self.fitted:
            self.fit()
        self.floor()
        self.app.dirty = True

    def clear(self, message):
        self.identity, self.zone, self.place, self.track, self.current = '', None, None, [], -1
        self.scale, self.following, self.fitted = 0.0, True, False
        if self.title != 'Map':
            self.reset('Map')
        self.message(message)

    def load(self, name):
        generation = store.read(store.STATE / 'active.json').get('current', '')
        path = store.STATE / 'generations' / generation / 'server/navmeshes' / (name + '.nav')
        identity = self.identity

        def work(task):
            if not re.fullmatch(r'[A-Za-z0-9_ .\[\]-]{1,100}', name) or not path.is_file():
                raise FileNotFoundError(name)
            return Zone(path)

        def done(task):
            if self.identity == identity:
                self.zone, self.loading = task.result, False
                self.floor()
        self.app.start(work, done)

    def floor(self):
        if not self.zone or not self.place or self.zone.floors.count() < 2:
            return
        self.current = self.zone.floors.follow(self.current, *self.place[:3])
        wanted, zone = self.current if self.choice == self.AUTO else self.choice, self.zone
        if wanted >= 0 and wanted not in zone.pictures:
            zone.pictures[wanted] = None   # being drawn
            threading.Thread(target=lambda: (zone.pictures.__setitem__(wanted, zone.draw(wanted)), self.app.later(lambda: None)), daemon=True).start()

    def close_up(self):
        return max(1.0, min(self.area) / 145)

    def fit(self):
        if not self.place:
            return
        left, top, right, bottom = (self.place[0] - 5, self.place[1] - 5, self.place[0] + 5, self.place[1] + 5)
        if self.zone:
            left, top, right, bottom = min(left, self.zone.left), min(top, self.zone.top), max(right, self.zone.right), max(bottom, self.zone.bottom)
        self.center = ((left + right) / 2, (top + bottom) / 2)
        self.scale = min((self.area[0] - 32) / (right - left), (self.area[1] - 32) / (bottom - top))
        self.following, self.fitted = False, True

    def follow(self):
        if self.place:
            self.center, self.following = self.place[:2], True
            if self.fitted:
                self.scale, self.fitted = self.close_up(), False

    def zoom(self, factor):
        if self.scale:
            self.scale, self.fitted = max(.025, min(18.0, self.scale * factor)), False

    def drag(self, dx, dy):
        if self.scale:
            self.center = (self.center[0] - dx / self.scale, self.center[1] - dy / self.scale)
            self.following = self.fitted = False

    def next_floor(self):
        count = self.zone.floors.count()
        self.choice = self.ALL if self.choice == self.AUTO else 0 if self.choice == self.ALL else self.choice + 1 if self.choice + 1 < count else self.AUTO
        self.floor()

    def floor_name(self):
        count = self.zone.floors.count()
        if self.choice == self.ALL:
            return 'All floors'
        if self.choice == self.AUTO:
            return f'Auto {self.current + 1}/{count}' if self.current >= 0 else 'Auto'
        return f'Floor {self.choice + 1}/{count}'

    def axis(self, name, value):
        """The right stick moves the map and the triggers zoom."""
        value = value if abs(value) > .2 else 0
        if name in ('rx', 'ry'):
            self.pan[name == 'ry'] = value
        elif name in ('lt', 'rt'):
            self.zooming = value if name == 'rt' else -value
        else:
            return False
        return True

    def moving(self):
        """Called for each picture while a stick or trigger is held."""
        if any(self.pan):
            self.drag(-self.pan[0] * 14, -self.pan[1] * 14)
        if self.zooming:
            self.zoom(1 + self.zooming * .04)
        return any(self.pan) or bool(self.zooming)

    def build(self, ui):
        if self.place is None:
            return super().build(ui)
        buttons = [self.button('Out', lambda: self.zoom(.625)), self.button('In', lambda: self.zoom(1.6)), self.button('Follow', self.follow, style='selected' if self.following else 'normal'),
                   self.button('Whole zone', self.fit, style='selected' if self.fitted else 'normal', weight=1.4)]
        if self.zone and self.zone.floors.count() > 1:
            buttons.append(self.button(self.floor_name(), self.next_floor, weight=1.4))
        buttons.append(self.button('Map in the game', lambda: self.app.press_in_game('text', '/map'), weight=1.8))
        chart = Drawing(None, ui.app.canvas.height - 100 - 56 - 80, self.paint)
        chart.drag, chart.wheel = self.drag, lambda steps: self.zoom(1.25 ** steps)
        ui.row(chart)
        ui.row(*buttons)

    def paint(self, canvas, x, y, w, h, focused):
        self.area = (w, h)
        c, theme = canvas.context, canvas.theme
        canvas.fill(x, y, w, h, SEA)
        canvas.clip(x, y, w, h)
        screen = lambda px, py: (x + w / 2 + (px - self.center[0]) * self.scale, y + h / 2 + (py - self.center[1]) * self.scale)
        if self.zone:
            shown = self.current if self.choice == self.AUTO else self.choice
            picture = self.zone.pictures.get(shown) or self.zone.pictures[-2]
            left, top = screen(self.zone.left, self.zone.top)
            stretch = (self.zone.right - self.zone.left) * self.scale / picture.get_width()
            c.save()
            c.translate(left, top)
            c.scale(stretch, stretch)
            c.set_source_surface(picture)
            c.get_source().set_filter(cairo.FILTER_BILINEAR)
            c.paint()
            c.restore()
        unit = 1
        while unit * self.scale < 60:
            unit *= 2
        spacing, (ox, oy) = unit * self.scale, screen(0, 0)
        canvas.color(0x619ed5, .16)
        c.set_line_width(1)
        gx = x + (ox - x) % spacing
        while gx < x + w:
            c.move_to(gx, y)
            c.line_to(gx, y + h)
            gx += spacing
        gy = y + (oy - y) % spacing
        while gy < y + h:
            c.move_to(x, gy)
            c.line_to(x + w, gy)
            gy += spacing
        c.stroke()
        for index, point in enumerate(self.track):
            jump = index == 0 or math.dist(point, self.track[index - 1]) > 65
            (c.move_to if jump else c.line_to)(*screen(*point))
        canvas.color(theme.accent)
        c.set_line_width(2.5)
        c.stroke()
        px, py, _, rotation = self.place
        c.save()
        c.translate(*screen(px, py))
        c.rotate(rotation * 2 * math.pi / 256)
        c.move_to(17, 0)
        c.line_to(-11, -10)
        c.line_to(-6, 0)
        c.line_to(-11, 10)
        c.close_path()
        canvas.color(theme.background)
        c.set_line_width(5)
        c.stroke_preserve()
        canvas.color(theme.gold)
        c.fill()
        c.restore()
        canvas.text(x + w - 46, y + 9, 'N', 'small', theme.gold)
        canvas.icon('north', x + w - 32, y + 9, 22, theme.gold)
        state = 'Loading the ground…' if self.loading else 'Your trail only; this zone has no map file' if not self.zone else ''
        canvas.text(x + 12, y + h - 30, state or f'X {px:.1f}   Z {-py:.1f}', 'small', theme.text)
        canvas.unclip()
        canvas.box(x, y, w, h, None, theme.border, r=4)
