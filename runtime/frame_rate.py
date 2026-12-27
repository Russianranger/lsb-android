"""The launcher's side of the frame rate control: shared file, receipt, support text.

The game side is windows/frame-rate.c; keep both layouts in step. The receipt
holds numbers and fixed words only: no addresses, names, paths or account text.
"""
import json
import re
import struct
import time
from pathlib import Path

MAGIC, VERSION, WINDOWS, EVENTS, BUCKETS = 0x31525346, 1, 3600, 64, 64
MODES = {'30': 0, '60': 1, 'auto': 2}
LOADED, ATTACHED, WORLD_KNOWN, SHORT_WAITS, PACING, FINISHED = 1, 2, 4, 8, 16, 32
HOLDS = ('', 'chosen', 'lobby', 'too_slow', 'heat')
UNAVAILABLE = (
    '', 'The game module was not found.',
    'This client version paces its frames in a way that is not known here.',
    'This client version paces its frames in a way that is not known here (2).',
    'This client version has no frame rate setting that is known here.',
    "The client's code could not be opened for the change.",
    'The client did not use the expected frame settings.',
    'Windows reported an unusable clock.')

HEADER = struct.Struct('<4I3Ii4I4I4I4I4I3Q')
TOTALS = struct.Struct('<6Q')
HISTOGRAMS = struct.Struct('<%dI' % (4*BUCKETS))
WINDOW = struct.Struct('<3H6B')
EVENT = struct.Struct('<I2B3H')
CHORES = struct.Struct('<16I')
CHORE_FIELDS = ('state net_asked net_kept net_slowest_us net_refreshed metric_asked metric_kept metric_slowest_us '
                'input_asked input_kept locks lock_kernel lock_quick lock_shared').split()
CHORES_AT = HEADER.size + TOTALS.size + HISTOGRAMS.size + WINDOW.size*WINDOWS + EVENT.size*EVENTS
CRASH, PLACE, PLACES = struct.Struct('<4I'), struct.Struct('<24sI'), 8
CRASH_AT = CHORES_AT + CHORES.size
SIZE = CRASH_AT + CRASH.size + PLACE.size*PLACES
CONTROL = struct.Struct('<3Ii')  # mode, heat, frame_ns, steer_ns
CONTROL_AT = 16
assert (HEADER.size, CHORES_AT, CRASH_AT, SIZE) == (136, 45176, 45240, 45480)


def snapshot(path):
    """A copy of the report that the game was not writing at the time, or None."""
    data = b''
    for _ in range(20):
        try:
            data = Path(path).read_bytes()
        except OSError:
            return None
        if len(data) != SIZE:
            return None
        magic, version, size, sequence = struct.unpack_from('<4I', data)
        if not magic:
            return None
        if magic != MAGIC or version != VERSION or size != SIZE:
            raise ValueError('Unsupported frame rate report')
        if not sequence & 1 and Path(path).read_bytes()[12:16] == data[12:16]:
            return data
        time.sleep(.002)
    return data  # the game ended in the middle of a copy; every field still has a sane range


def ratio(part, whole, digits=1, scale=1):
    return round(scale*part/whole, digits) if whole else None


def percentile(buckets, share, width):
    """The upper edge of the bucket that holds this share of the frames."""
    wanted, seen = share*sum(buckets), 0
    for index, count in enumerate(buckets):
        seen += count
        if count and seen >= wanted:
            return round((index+1)*width, 1)
    return None


def chores(data):
    """What the client asked Windows for, and what it got without asking: windows/game-chores.h."""
    c = dict(zip(CHORE_FIELDS, CHORES.unpack_from(data, CHORES_AT)))
    active = [bool(c['state'] >> n & 1) for n in range(4)]
    return dict(
        network=dict(active=active[0], asked=c['net_asked'], from_memory=c['net_kept'], slowest_ms=c['net_slowest_us']/1000, refreshed=c['net_refreshed']),
        window=dict(active=active[1], asked=c['metric_asked'], from_memory=c['metric_kept'], slowest_ms=c['metric_slowest_us']/1000),
        input=dict(active=active[2], asked=c['input_asked'], left_out=c['input_kept']),
        locks=dict(active=active[3], found=c['locks'], through_kernel=c['lock_kernel'], without_kernel=c['lock_quick'], shared=c['lock_shared']))


def last_error(data):
    """The last error in the game's process, from windows/crash-note.h. It says why the game
    stopped only if it did stop: programs also run into errors that they expect."""
    count, code, kind, places = CRASH.unpack_from(data, CRASH_AT)
    if not count:
        return {}
    rows = []
    for n in range(min(places, PLACES)):
        name, offset = PLACE.unpack_from(data, CRASH_AT+CRASH.size+PLACE.size*n)
        name = name.split(b'\0')[0].decode('ascii', 'replace')
        rows.append('%s+0x%x' % (name, offset) if re.fullmatch(r'[\w.-]{1,23}', name, re.A) else 'outside')
    access = [word for bit, word in ((1, 'read'), (2, 'write'), (4, 'run')) if kind & bit]
    return dict(last_error=dict(code='%08x' % code, at=rows[0] if rows else 'unknown', callers=rows[1:], access=access[0] if access else None,
                                near_zero=bool(kind & 8), game_thread=bool(kind & 16), errors_seen=count))


def analyse(data):
    header = HEADER.unpack_from(data)
    (_, _, _, _, mode, heat, frame_ns, steer, _, _, state, unavailable, target, hold, world, first,
     windows, events, loads, repaired, late30, late60, short_waits, full_waits, margin, oversleep, failures, _,
     second, played, moved) = header
    frames, times, works = (TOTALS.unpack_from(data, HEADER.size)[n:n+2] for n in (0, 2, 4))
    counts = HISTOGRAMS.unpack_from(data, HEADER.size+TOTALS.size)
    base = HEADER.size+TOTALS.size+HISTOGRAMS.size
    late = (late30, late60)
    names = {value: key for key, value in MODES.items()}
    report = dict(state='pacing' if state & PACING else 'unavailable' if unavailable else 'attached' if state & ATTACHED else 'loaded',
                  mode=names.get(mode, 'unknown'), hot=bool(heat), chores=chores(data), **last_error(data))
    if unavailable:
        report['reason'] = UNAVAILABLE[unavailable] if unavailable < len(UNAVAILABLE) else 'Unknown reason %d.' % unavailable
    if not state & PACING or not second:
        return report
    for index, label in ((1, 'at_60'), (0, 'at_30')):
        if not frames[index]:
            continue
        work, whole = counts[index*BUCKETS:(index+1)*BUCKETS], counts[(2+index)*BUCKETS:(3+index)*BUCKETS]
        report[label] = dict(
            seconds=round(times[index]/second), fps=ratio(frames[index]*second, times[index]),
            work_ms=dict(average=ratio(works[index]*1000, frames[index]*second, 2), median=percentile(work, .5, .5),
                         most=percentile(work, .95, .5)),
            frame_ms_most=percentile(whole, .95, 1), late_percent=ratio(late[index], frames[index], 2, 100))
    # The client on its own would have lost this time: the reason for the whole exercise.
    report['world_speed_percent'] = ratio(moved, played, 2, 100)
    report['frames_corrected_percent'] = ratio(repaired, frames[0]+frames[1]+loads, 1, 100)
    report.update(loading_frames=loads, waits=dict(short=short_waits, full=full_waits, oversleep_us=oversleep//1000, margin_us=margin//1000),
                  display=dict(frame_ns=frame_ns, steer_ns=steer), lobby_known=bool(state & WORLD_KNOWN), failures=failures,
                  first_divisor=first, now=dict(target=60 if target else 30, hold=HOLDS[hold] if hold < len(HOLDS) else 'unknown', world=bool(world)))
    rows = [WINDOW.unpack_from(data, base+WINDOW.size*(n % WINDOWS)) for n in range(max(0, windows-WINDOWS), windows)]
    if rows:
        span, work, longest, shown = rows[-1][:4]
        report['now'].update(fps=ratio(shown*1000, span), work_ms=work/100)
    report['timeline'] = timeline(rows)
    changes, at = [], base+WINDOW.size*WINDOWS
    for n in range(max(0, events-EVENTS), events):
        window, to, why, fps10, work, _ = EVENT.unpack_from(data, at+EVENT.size*(n % EVENTS))
        changes.append(dict(second=window, target=to, reason=HOLDS[why] if 0 < why < len(HOLDS) else 'fits_again', fps=fps10/10, work_ms=work/100))
    report['changes'] = changes
    return report


def timeline(rows, parts=60):
    """The session in at most sixty steps: [seconds, target, FPS, work in ms, longest frame in ms, late frames, loading]."""
    if not rows:
        return []
    step, result = -(-len(rows)//parts), []
    for start in range(0, len(rows), step):
        part = rows[start:start+step]
        span, shown = sum(r[0] for r in part), sum(r[3] for r in part)
        result.append([round(span/1000), max(set(r[5] for r in part), key=[r[5] for r in part].count), ratio(shown*1000, span) or 0,
                       ratio(sum(r[1]*r[3] for r in part), shown*100, 1) or 0, round(max(r[2] for r in part)/100), sum(r[4] for r in part),
                       sum(r[8] for r in part)])
    return result


class FrameRate:
    """One launch with the frame rate control. Never raises: without it, the game keeps its own 30 FPS."""
    INTERVAL = 10

    def __init__(self, session, mode, folder=Path('/session'), logs=Path('/logs')):
        self.session, self.mode = session, mode
        self.path, self.output = folder/'frame-rate.bin', logs/'frame-rate.json'
        self.usable, self.written, self.reported = None, float('-inf'), False
        self.write(dict(state='not_started'))

    def unavailable(self, reason):
        self.usable = False
        self.write(dict(state='unavailable', reason=reason))

    def prepare(self):
        """Create the shared file at full size, with the chosen mode in it. The app
        may change mode, heat and display timing during play; the game only reads them."""
        if self.usable is False:
            return {}
        try:
            self.path.unlink(missing_ok=True)
            with open(self.path, 'xb') as stream:
                stream.truncate(SIZE)
                stream.seek(CONTROL_AT)
                stream.write(CONTROL.pack(MODES[self.mode], 0, 0, 0))
        except (OSError, KeyError) as error:
            self.unavailable('The shared settings could not be created (%s).' % type(error).__name__)
            return {}
        self.usable = True
        self.write(dict(state='waiting'))
        return {'LSB_FRAME_RATE': 'Z:'+str(self.path).replace('/', '\\')}

    def started(self, loader, accelerated=True):
        self.written = time.monotonic()

    def write(self, body):
        report = dict(format=1, session_id=self.session, policy='fixed_metadata_only', requested=self.mode, **body)
        try:
            temporary = self.output.with_suffix('.new')
            temporary.write_text(json.dumps(report)+'\n')
            temporary.replace(self.output)
        except OSError:
            pass

    def update(self):
        try:
            data = snapshot(self.path)
            if data is not None:
                self.write(analyse(data))
                self.reported = True
            elif not self.reported:
                self.write(dict(state='not_loaded', reason='The frame rate control did not start inside the game.'))
        except Exception as error:  # a damaged report must not end a game session
            if not self.reported:
                self.write(dict(state='unreadable', reason=type(error).__name__))

    def poll(self):
        if self.usable and time.monotonic()-self.written >= self.INTERVAL:
            self.update()
            self.written = time.monotonic()

    def last_error(self):
        """Where the game stopped, for the message on the screen. None if that is not known."""
        try:
            data = snapshot(self.path) if self.usable else None
            return last_error(data).get('last_error') if data else None
        except Exception:
            return None

    def finish(self):
        if not self.usable:
            return
        self.usable = False
        self.update()
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
