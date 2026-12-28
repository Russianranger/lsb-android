"""The processor cores that the game runs on, for one launch.

Android puts cores to sleep that have little to do, and the kernel then leaves them out when
a program asks which ones it may use. Wine asks once, when its first program starts, and
holds every later thread to the answer. A game could lose the fastest core for a whole
session because that core was asleep for a moment. windows/client-launch.c undoes this.

That alone does not bring the game's main thread there. It also waits a lot, so it never
looks busy enough to the scheduler, which keeps it on a middle core. Here it gets the
fastest core for itself, and everything else of this session stays off it. When Android
reports heat, or holds that core at a clock speed at which another one is faster, the main
thread goes back to the others until that is over.

Only the choice of cores changes, for processes of this session. Nothing here may stop a
launch: every failure turns into a word in the report. The report holds core numbers,
shares and clock speeds.
"""
import json
import os
from pathlib import Path
import re
import statistics
import time

CPU, GPU, PROC = Path('/sys/devices/system/cpu'), Path('/sys/class/kgsl/kgsl-3d0'), Path('/proc')
AROUND = ('wineserver', 'Xtigervnc', 'x11-frame-bridge')
WARM, COOL = 2, 0  # Android's throttling status: let go from moderate, come back at none


def listed(text):
    """'0-4,6' as a set."""
    cores = set()
    for part in text.strip().split(','):
        first, _, last = part.partition('-')
        cores.update(range(int(first), int(last or first)+1))
    return cores


def allowed(task='self', proc=PROC):
    """The cores that a thread may use, also those that are asleep now. The kernel's own
    answer to that question, sched_getaffinity, leaves them out. None if it is gone."""
    try:
        text = (proc/str(task)/'status').read_text()
        return listed(re.search(r'^Cpus_allowed_list:\s*(\S+)', text, re.M)[1])
    except (OSError, ValueError, TypeError):
        return None


def speeds(cores, folder=CPU):
    """Relative speed of every core, or an empty answer where the kernel does not say."""
    for name in ('cpu_capacity', 'cpufreq/cpuinfo_max_freq'):
        try:
            return {core: int((folder/('cpu%d' % core)/name).read_text()) for core in cores}
        except (OSError, ValueError):
            continue
    return {}


def fastest(speed):
    """The core for the game's main thread: the fastest, if at most one other comes close.
    On a chip with many equal cores, the system already chooses well."""
    if len(speed) < 4:
        return None
    best = max(speed, key=lambda core: (speed[core], core))
    return best if sum(value >= speed[best]*.95 for value in speed.values()) <= 2 else None


def mask(cores):
    return sum(1 << core for core in cores)


def unmask(value):
    return [core for core in range(32) if value >> core & 1]


class Reading:
    """A small file of the kernel, kept open. Opening one costs far more inside PRoot."""
    def __init__(self, path):
        self.path, self.fd = Path(path), None

    def text(self):
        try:
            if self.fd is None:
                self.fd = os.open(self.path, os.O_RDONLY | os.O_CLOEXEC)
            return os.pread(self.fd, 1024, 0).decode('ascii', 'replace')
        except OSError:
            self.close()
            return ''

    def number(self):
        found = re.match(r'\s*(\d+)', self.text())
        return int(found[1]) if found else None

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class GameCores:
    """One launch. Never raises: without it, the system places the game."""
    LOOK, AGAIN, CLOCKS = 2, 30, 10  # seconds: the main thread, everything around it, clock speeds

    def __init__(self, session, wanted=True, folder=Path('/session'), logs=Path('/logs'), cpu=CPU, gpu=GPU, proc=PROC):
        self.session, self.wanted, self.folder, self.output, self.proc = session, wanted, folder, logs/'game-cores.json', proc
        self.cores = allowed(proc=proc) or set()
        self.speed = speeds(self.cores, cpu)
        self.fast = fastest(self.speed) if wanted else None
        self.rest = self.cores-{self.fast}
        self.state = 'waiting' if self.fast is not None else 'left_to_system' if wanted else 'switched_off'
        self.loader, self.pid, self.started_at = '', None, None
        self.placed = self.undone = self.refused = 0
        self.on = {}  # how often the main thread was seen on each core
        self.given, self.out = None, False
        self.away = {reason: dict(times=0, seconds=0.0, since=None) for reason in ('heat', 'limit')}
        self.next_look = self.next_round = self.next_clock = self.next_search = float('-inf')
        self.part_file, self.stat = Reading(folder/'frame-rate.bin'), None
        # One core of each kind stands for the others of its kind.
        kinds = {}
        for core in sorted(self.speed):
            kinds.setdefault(self.speed[core], []).append(core)
        self.clocks = [dict(cores=cores, now=Reading(cpu/('cpu%d' % cores[0])/'cpufreq/scaling_cur_freq'), limit=Reading(cpu/('cpu%d' % cores[0])/'cpufreq/scaling_max_freq'),
                            top=Reading(cpu/('cpu%d' % cores[0])/'cpufreq/cpuinfo_max_freq').number(), seen=[], limits=[]) for _, cores in sorted(kinds.items())]
        self.gpu = dict(busy=Reading(gpu/'gpu_busy_percentage'), clock=Reading(gpu/'gpuclk'), top=Reading(gpu/'max_gpuclk').number(), seen=[], clocks=[])
        self.write()

    # The interface of the other helpers: prepare, started, poll, finish.
    def prepare(self):
        # New threads of the game get these cores from Wine; the main one is moved below.
        return {'LSB_GAME_CORES': '%x' % mask(self.rest)} if self.fast is not None else {}

    def started(self, loader, accelerated=True):
        self.loader, self.started_at = loader, time.monotonic()

    def poll(self):
        try:
            self.look(time.monotonic())
        except Exception as error:  # a detail of the kernel must not end a game session
            self.state, self.fast = 'stopped_'+type(error).__name__, None
            self.write()

    def finish(self):
        if self.started_at is None and self.state == 'waiting':
            self.state = 'not_started'
        self.write()
        for reading in [self.part_file, self.stat, self.gpu['busy'], self.gpu['clock'], *(c[k] for c in self.clocks for k in ('now', 'limit'))]:
            if reading is not None:
                reading.close()

    def heat(self, now):
        """Android's throttling status, which the app writes once a second."""
        try:
            status = int((self.folder/'heat').read_text())
        except (OSError, ValueError):
            status = 0
        self.stay_away('heat', status >= WARM or self.away['heat']['since'] is not None and status > COOL, now)

    def limits(self, now):
        """The system, or the device's power mode, can hold the fastest core so low that another is faster."""
        fast, others = 0, [0]
        for kind in self.clocks:
            limit = kind['limit'].number()
            effective = self.speed[kind['cores'][0]]*(limit/kind['top'] if limit and kind['top'] else 1)
            if self.fast in kind['cores']:
                fast = effective
            else:
                others.append(effective)
        # Coming back takes a little more, so that it does not change all the time.
        self.stay_away('limit', fast < max(others)*(1.05 if self.away['limit']['since'] is not None else 1), now)

    def stay_away(self, reason, on, now):
        entry = self.away[reason]
        if on and entry['since'] is None:
            entry.update(since=now, times=entry['times']+1)
        elif not on and entry['since'] is not None:
            entry.update(since=None, seconds=entry['seconds']+now-entry['since'])

    def left_out(self):
        """True while a recording goes without the fastest core, to compare: windows/frame-rate.c."""
        from frame_rate import PART_AT, PARTS
        data = b''
        try:
            if self.part_file.fd is None:
                self.part_file.text()
            data = os.pread(self.part_file.fd, 4, PART_AT) if self.part_file.fd is not None else b''
        except OSError:
            self.part_file.close()
        return len(data) == 4 and PARTS.get(int.from_bytes(data, 'little')) == 'fast_core'

    def look(self, now):
        if self.started_at is None:
            return
        if now >= self.next_clock:
            self.next_clock = now+self.CLOCKS
            self.note_clocks()
        if self.pid is None or not self.running():
            if now < self.next_search:
                return
            self.next_search = now+1
            self.find()
            if self.pid is None:
                return
        self.where()
        if self.fast is None:
            return
        out = self.left_out()
        if out == self.out and now < self.next_look:
            return
        self.out, self.next_look = out, now+self.LOOK
        self.heat(now)
        self.limits(now)
        self.place(self.pid, self.rest if out or any(entry['since'] is not None for entry in self.away.values()) else {self.fast})
        if now >= self.next_round:
            self.next_round = now+self.AGAIN
            self.everything_else()
            self.write()

    def find(self):
        from frame_profile import find_process
        pid = find_process(self.loader)
        if pid is not None:
            if self.stat is not None:
                self.stat.close()
            self.pid, self.stat, self.given = pid, Reading(self.proc/str(pid)/'stat'), None
            self.next_look = self.next_round = float('-inf')

    def running(self):
        text = self.stat.text()
        if text and text.rsplit(')', 1)[-1].split()[:1] not in ([], ['Z'], ['X']):
            return True
        self.pid = None
        return False

    def where(self):
        """On which core the main thread was last."""
        fields = self.stat.text().rsplit(')', 1)[-1].split()
        if len(fields) > 36:
            self.on[int(fields[36])] = self.on.get(int(fields[36]), 0)+1

    def place(self, thread, cores):
        before, main = allowed(thread, self.proc), thread == self.pid
        if before is None or before == cores:
            return
        try:
            os.sched_setaffinity(thread, cores)
        except ProcessLookupError:
            return
        except OSError:
            if main:
                self.refused += 1
                self.state = 'placed' if self.placed else 'refused'
            return
        if main:
            # The system can give all cores back, for example when the app returns to the screen.
            self.undone += cores == self.given
            self.placed += 1
            self.given, self.state = cores, 'placed'

    def threads(self, process):
        try:
            return [int(name) for name in os.listdir(self.proc/str(process)/'task')]
        except OSError:
            return []

    def everything_else(self):
        """The game's other threads, and the programs that work for it, stay off the fast core."""
        around = []
        try:
            tracer = re.search(r'^TracerPid:\s*(\d+)', (self.proc/'self/status').read_text(), re.M)
            around = [int(tracer[1])] if tracer and int(tracer[1]) else []  # this session's PRoot
            for name in os.listdir(self.proc):
                if name.isdigit():
                    try:
                        if (self.proc/name/'comm').read_text().strip() in AROUND:
                            around.append(int(name))
                    except OSError:
                        pass
        except OSError:
            pass
        for process in [self.pid, *around]:
            for thread in self.threads(process):
                if thread != self.pid:
                    self.place(thread, self.rest)

    def note_clocks(self):
        for kind in self.clocks:
            for name, kept in (('now', 'seen'), ('limit', 'limits')):
                value = kind[name].number()
                if value:
                    kind[kept].append(value//1000)
        busy, clock = self.gpu['busy'].number(), self.gpu['clock'].number()
        if busy is not None:
            self.gpu['seen'].append(busy)
        if clock:
            self.gpu['clocks'].append(clock//1000000)

    def report(self):
        given = {}
        try:
            given = json.loads((self.folder/'loader-process.json').read_text()).get('cores') or {}
        except (OSError, ValueError, AttributeError):
            pass
        away = {reason: round(entry['seconds']+(time.monotonic()-entry['since'] if entry['since'] is not None else 0)) for reason, entry in self.away.items()}
        body = dict(state=self.state, cores=sorted(self.cores), speed=[self.speed[c] for c in sorted(self.speed)], fast_core=self.fast)
        if given.get('awake'):
            # Without a correction, Wine would have kept the game on these.
            body.update(awake_at_start=unmask(given['awake']), given=unmask(given.get('given', 0)))
        looks = sum(self.on.values())
        if looks:
            body.update(looks=looks, main_thread_percent={str(core): round(100*self.on[core]/looks, 1) for core in sorted(self.on, key=lambda c: -self.on[c])})
            if self.fast is not None:
                body['on_fast_core_percent'] = round(100*self.on.get(self.fast, 0)/looks, 1)
        body.update(placed=self.placed, undone_by_system=self.undone, refused=self.refused, released_for_heat=self.away['heat']['times'], hot_seconds=away['heat'],
                    released_for_limit=self.away['limit']['times'], limited_seconds=away['limit'])
        body['clock_mhz'] = [dict(cores=k['cores'], top=k['top']//1000 if k['top'] else None, limit=[min(k['limits']), max(k['limits'])] if k['limits'] else None,
                                  median=round(statistics.median(k['seen'])) if k['seen'] else None) for k in self.clocks]
        if self.gpu['seen'] or self.gpu['clocks']:
            body['graphics'] = dict(busy_percent=dict(median=round(statistics.median(self.gpu['seen'])), most=max(self.gpu['seen'])) if self.gpu['seen'] else None,
                                    clock_mhz=dict(median=round(statistics.median(self.gpu['clocks'])), top=self.gpu['top']//1000000 if self.gpu['top'] else None) if self.gpu['clocks'] else None)
        return body

    def write(self):
        try:
            text = json.dumps(dict(format=1, session_id=self.session, policy='fixed_metadata_only', requested=self.wanted, **self.report()))+'\n'
            temporary = self.output.with_suffix('.new')
            temporary.write_text(text)
            temporary.replace(self.output)
        except (OSError, ValueError, KeyError, TypeError):
            pass
