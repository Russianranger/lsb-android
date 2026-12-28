"""Host side of the opt-in frame stall profile. The game side is
windows/frame-profile.c; keep both layouts in step.

For one launch it records which call, or which stretch of the game's own code,
fills the frames that take too long. A small sampler adds what the kernel saw
the game's main thread doing at the time: running, waiting for a CPU, blocked
in a system call, or stopped by PRoot. The client's main thread often waits for
its own worker threads, so the sampler also shows who else was busy then.

The report holds names from import tables, module-relative call sites, counts,
durations, system call numbers and kernel wait names. It never holds paths,
file contents, addresses, window titles, input or account text. Nothing here
may stop a launch: every failure turns into a reason in the report.
"""
from array import array
import base64
from collections import Counter
import json
import os
from pathlib import Path
import platform
import re
import statistics
import struct
import threading
import time
import zlib

SIZE = 530712
MAGIC, VERSION = 0x31505346, 2
SLOTS, SITES, STALLS, FRAMES, HISTOGRAM, CALLS, GAPS, OTHERS, APARTS = 1024, 2048, 512, 16384, 128, 5, 3, 1024, 64
HEADER = struct.Struct('<8I7Q18Q12I')
FIELDS = ('magic version size sequence process thread state errors tsc_start qpc_start tsc_now qpc_now qpc_frequency ticks_per_second calls '
          'normal_frames normal_whole normal_call normal_sleep normal_wait normal_present '
          'stall_frames stall_whole stall_call stall_sleep stall_wait stall_present '
          'long_frames long_whole long_call long_sleep long_wait long_present '
          'slots sites frames stalls lost_sites lost_depth muted stall_ms long_ms others compared aparts').split()
SLOT = struct.Struct('<4BI20s44s')
SITE = struct.Struct('<4I8Q3IH2B4sI')
STALL = struct.Struct('<2IQ4I')
CALL = struct.Struct('<8I')
GAP = struct.Struct('<6I')
OTHER = struct.Struct('<4IQIH2B4sI')
APART = struct.Struct('<2Q')
TIMES_AT = HEADER.size + HISTOGRAM * 8
SLOTS_AT = TIMES_AT + FRAMES * 4
SITES_AT = SLOTS_AT + SLOTS * SLOT.size
STALLS_AT = SITES_AT + SITES * SITE.size
STALL_SIZE = STALL.size + CALLS * CALL.size + GAPS * GAP.size
OTHERS_AT = STALLS_AT + STALLS * STALL_SIZE
APARTS_AT = OTHERS_AT + OTHERS * OTHER.size
assert len(FIELDS) == 45 and HEADER.size == 280 and APARTS_AT + APARTS * APART.size == SIZE

MODULES = ('other', 'FFXiMain', 'FFXi', 'polcore')
STATES = ('loaded', 'main_imports', 'core_imports', 'device', 'input', 'sound', 'finished')
# Calls that may take long only because they wait for somebody else. A surface waits for the graphics chip.
WAITS = re.compile(r'^d3d8\.surface!LockRect$|!(Sleep|SleepEx|EnterCriticalSection|(Msg)?WaitFor\w+|WSAWait\w+|GetMessage[AW]|select|recv|recvfrom|accept|WSARecv\w*)$')
NAME = re.compile(r'[A-Za-z0-9_.@?$#-]{1,43}')
ORDINALS = {
    'ws2_32.dll': {1: 'accept', 2: 'bind', 3: 'closesocket', 4: 'connect', 5: 'getpeername', 6: 'getsockname', 7: 'getsockopt',
                   8: 'htonl', 9: 'htons', 10: 'ioctlsocket', 11: 'inet_addr', 12: 'inet_ntoa', 13: 'listen', 14: 'ntohl', 15: 'ntohs',
                   16: 'recv', 17: 'recvfrom', 18: 'select', 19: 'send', 20: 'sendto', 21: 'setsockopt', 22: 'shutdown', 23: 'socket',
                   51: 'gethostbyaddr', 52: 'gethostbyname', 57: 'gethostname', 111: 'WSAGetLastError', 112: 'WSASetLastError',
                   115: 'WSAStartup', 116: 'WSACleanup', 151: '__WSAFDIsSet'},
    'dsound.dll': {1: 'DirectSoundCreate', 11: 'DirectSoundCreate8'},
}
# asm-generic numbers, used by ARM64 only.
SYSCALLS = {8: 'getxattr', 17: 'getcwd', 22: 'epoll_pwait', 25: 'fcntl', 29: 'ioctl', 32: 'flock', 34: 'mkdirat', 35: 'unlinkat', 38: 'renameat', 43: 'statfs',
            46: 'ftruncate', 48: 'faccessat', 56: 'openat', 57: 'close', 61: 'getdents64', 62: 'lseek', 63: 'read', 64: 'write', 67: 'pread64', 68: 'pwrite64',
            72: 'pselect6', 73: 'ppoll', 78: 'readlinkat', 79: 'newfstatat', 80: 'fstat', 82: 'fsync', 83: 'fdatasync', 98: 'futex', 101: 'nanosleep',
            113: 'clock_gettime', 115: 'clock_nanosleep', 124: 'sched_yield', 129: 'kill', 131: 'tgkill', 135: 'rt_sigprocmask', 160: 'uname', 165: 'getrusage',
            172: 'getpid', 178: 'gettid', 198: 'socket', 200: 'bind', 202: 'accept', 203: 'connect', 204: 'getsockname', 205: 'getpeername', 206: 'sendto',
            207: 'recvfrom', 208: 'setsockopt', 209: 'getsockopt', 210: 'shutdown', 211: 'sendmsg', 212: 'recvmsg', 214: 'brk', 215: 'munmap', 220: 'clone',
            222: 'mmap', 226: 'mprotect', 227: 'msync', 233: 'madvise', 260: 'wait4', 276: 'renameat2', 283: 'membarrier', 291: 'statx', 435: 'clone3',
            439: 'faccessat2'}


def snapshot(path):
    """One consistent copy, or None. An odd or changed sequence is a write in progress."""
    for _ in range(20):
        with open(path, 'rb') as stream:
            data = stream.read(SIZE + 1)
            stream.seek(12)
            again = stream.read(4)
        if len(data) != SIZE:
            return None
        sequence = struct.unpack_from('<I', data, 12)[0]
        if sequence and not sequence & 1 and again == data[12:16]:
            return data
        if not sequence:
            return None
        time.sleep(.01)
    return None


def text(raw, fallback):
    value = raw.split(b'\0', 1)[0].decode('ascii', 'replace')
    return value if NAME.fullmatch(value) else fallback


class Decoder:
    def __init__(self, data):
        head = dict(zip(FIELDS, HEADER.unpack_from(data)))
        if head['magic'] != MAGIC or head['version'] != VERSION or head['size'] != SIZE:
            raise ValueError('unsupported frame profile')
        self.data, self.head = data, head
        self.rate = head['ticks_per_second']
        self.names = []
        for i in range(min(head['slots'], SLOTS)):
            module, kind, muted, path, ordinal, dll, name = SLOT.unpack_from(data, SLOTS_AT + i * SLOT.size)
            dll = text(dll, 'unknown').lower()
            label = text(name, '') or ORDINALS.get(dll, {}).get(ordinal) or 'ordinal_%d' % ordinal
            self.names.append(dict(call=dll + '!' + label, kind=kind, muted=bool(muted), path=path))

    def ms(self, ticks):
        return ticks * 1000 / self.rate

    def call(self, slot):
        return self.names[slot]['call'] if slot < len(self.names) else 'unknown'

    @staticmethod
    def where(value):
        module, offset = value >> 28, value & 0xfffffff
        return '%s+0x%x' % (MODULES[module], offset) if 0 < module < len(MODULES) else 'other'

    def sites(self):
        rows, limit = [], self.head['tsc_now'] - self.head['tsc_start']
        normal, stalled_frames = max(1, self.head['normal_frames']), max(1, self.head['stall_frames'])
        for i in range(SITES):
            (slot, where, count, slow, total, longest, usual, stalled, _last, interval, own, own_stalled, intervals, stalls,
             shape, length, drive, folders, extension, level) = SITE.unpack_from(self.data, SITES_AT + i * SITE.size)
            # The game keeps counting during a copy, so ignore a value torn in half.
            if not count or slot >= len(self.names) or max(total, longest, usual, stalled, own, own_stalled) > limit:
                continue
            row = dict(call=self.call(slot), caller=self.where(where), calls=count, total_ms=self.ms(total), max_ms=self.ms(longest),
                       slow_calls=slow, slow_in_stalls=stalls, usual_ms_per_frame=self.ms(usual) / normal,
                       ms_per_stall=self.ms(stalled) / stalled_frames if self.head['stall_frames'] else 0.0, level=level,
                       code_ms_per_frame=self.ms(own) / normal, code_ms_per_stall=self.ms(own_stalled) / stalled_frames if self.head['stall_frames'] else 0.0)
            row['waits'] = bool(WAITS.search(row['call']))
            row['added_ms_per_stall'] = row['ms_per_stall'] - row['usual_ms_per_frame'] if self.head['stall_frames'] else 0.0
            if intervals:
                row['slow_every_ms'] = self.ms(interval / intervals)
            if length:
                row['argument'] = self.shape(shape, length, folders, drive, extension)
            rows.append(row)
        return rows

    @staticmethod
    def shape(value, length, folders, drive, extension):
        """What is kept of a file or key name: never the name itself."""
        return dict(hash='%08x' % value, length=length, folders=folders, drive=chr(drive) if 97 <= drive <= 122 else '',
                    extension=re.sub(r'[^a-z0-9]', '', extension.split(b'\0', 1)[0].decode('ascii', 'replace')))

    def others(self, stalls):
        """Slow calls on the game's other threads that sit inside the stalls, most telling first."""
        rows, total = {}, self.head['others']
        for n in range(min(total, OTHERS)):
            slot, where, thread, us, start, value, length, drive, folders, extension, _level = OTHER.unpack_from(self.data, OTHERS_AT + n * OTHER.size)
            if us and self.head['tsc_start'] < start <= self.head['tsc_now'] and not WAITS.search(self.call(slot)):
                row = rows.setdefault((slot, where), dict(call=self.call(slot), caller=self.where(where), spans=[], threads=set()))
                row['spans'].append((start, start + us * self.rate // 1000000))
                row['threads'].add(thread)
                if length:
                    row['argument'] = self.shape(value, length, folders, drive, extension)
        if not rows or not stalls:
            return []
        # The ring holds the newest calls, so compare only the time that it covers.
        since = min(s[0] for r in rows.values() for s in r['spans']) if total > OTHERS else self.head['tsc_start']
        windows = [(s['start'], s['start'] + int(s['ms'] * self.rate / 1000)) for s in stalls if s['start'] >= since]
        inside = sum(b - a for a, b in windows)
        outside = max(1, self.head['tsc_now'] - since - inside)
        found = []
        for row in rows.values():
            spans, threads = row.pop('spans'), row.pop('threads')
            shared = sum(max(0, min(b, d) - max(a, c)) for a, b in spans for c, d in windows)
            spent = sum(b - a for a, b in spans)
            row.update(threads=len(threads), calls=len(spans), average_ms=self.ms(spent / len(spans)),
                       in_stalls_percent=min(100.0, 100 * shared / max(1, inside)), otherwise_percent=min(100.0, 100 * (spent - shared) / outside))
            if row['in_stalls_percent'] - row['otherwise_percent'] >= 10:
                found.append(row)
        return sorted(found, key=lambda r: r['otherwise_percent'] - r['in_stalls_percent'])[:8]

    def stalls(self):
        kept = min(self.head['stalls'], STALLS)
        first = self.head['stalls'] - kept
        rows = []
        for n in range(first, self.head['stalls']):
            at = STALLS_AT + (n % STALLS) * STALL_SIZE
            frame, calls, start, us, call_us, sleep_us, present_us = STALL.unpack_from(self.data, at)
            row = dict(frame=frame, start=start, ms=us / 1000, calls=calls, in_calls_ms=call_us / 1000, sleep_ms=sleep_us / 1000,
                       present_ms=present_us / 1000, top=[], code=[])
            at += STALL.size
            for i in range(CALLS):
                slot, where, depth, spent, longest, offset, count, argument = CALL.unpack_from(self.data, at + i * CALL.size)
                if spent >= 1000:
                    row['top'].append(dict(call=self.call(slot), caller=self.where(where), depth=depth, ms=spent / 1000, longest_ms=longest / 1000,
                                           at_ms=offset / 1000, calls=count, argument=argument if slot < len(self.names) and self.names[slot]['path'] == 255 else None))
            at += CALLS * CALL.size
            for i in range(GAPS):
                before, before_at, after, after_at, spent, offset = GAP.unpack_from(self.data, at + i * GAP.size)
                if spent >= 1000:
                    row['code'].append(dict(after=self.call(before) + ' ' + self.where(before_at), before=self.call(after) + ' ' + self.where(after_at),
                                            ms=spent / 1000, at_ms=offset / 1000))
            row['code'].sort(key=lambda g: -g['ms'])
            rows.append(row)
        return rows

    def aparts(self):
        """Stretches in which the frame rate control went without a speed-up, to compare."""
        rows = [APART.unpack_from(self.data, APARTS_AT + i * APART.size) for i in range(min(self.head['aparts'], APARTS))]
        return [(self.clock(start), self.clock(end)) for start, end in rows if self.head['tsc_start'] < start < end]

    def frame_times(self):
        """(whole frame, work) pairs in 10 us units, oldest first."""
        total = self.head['frames']
        raw = self.data[TIMES_AT:TIMES_AT + FRAMES * 4]
        if total <= FRAMES:
            return raw[:total * 4]
        split = total % FRAMES * 4
        return raw[split:] + raw[:split]

    def clock(self, ticks):
        """Processor ticks to the QueryPerformanceCounter clock, in seconds."""
        h = self.head
        span = h['tsc_now'] - h['tsc_start']
        if span <= 0 or not h['qpc_frequency']:
            return 0.0
        return (h['qpc_start'] + (ticks - h['tsc_start']) * (h['qpc_now'] - h['qpc_start']) / span) / h['qpc_frequency']


def rounded(value):
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items() if v is not None}
    return [rounded(v) for v in value] if isinstance(value, list) else value


def average(d, kind):
    """Milliseconds per frame of one class: normal, stall or long."""
    h, count = d.head, max(1, d.head[kind + '_frames'])
    row = {k: d.ms(h[kind + '_' + k]) / count for k in ('whole', 'call', 'sleep', 'wait', 'present')}
    row['own_code'] = max(0.0, row['whole'] - row['call'])
    return row


def stretch(between, spans, sampler):
    """One stretch between two measured calls, over all stalls. It may be the game's own
    code, or a call that is not measured: what the thread did then tells them apart."""
    lengths, apart = [1000 * (b - a) for a, b in spans], [1000 * (b[0] - a[0]) for a, b in zip(spans, spans[1:])]
    row = dict(after=between[0], before=between[1], stalls=len(spans), average_ms=statistics.mean(lengths), max_ms=max(lengths),
               every_ms=statistics.median(apart) if len(apart) >= 3 else None)
    if sampler is not None:
        row['thread'] = sampler.during(spans)
    return row


def name_cause(suspects, own_percent, own_code):
    """The deepest call that explains most of the added time, or the game's own code."""
    best = max((r['explains_percent'] for r in suspects), default=0)
    if best >= max(50, own_percent):
        # A call made inside another measured call explains its parent as well.
        row = max((r for r in suspects if r['explains_percent'] >= best * .8), key=lambda r: (r['level'], r['explains_percent']))
        return dict(cause='call', call=row['call'], caller=row['caller'], explains_percent=row['explains_percent'], waits=row['waits'])
    if own_percent >= 50:
        found = dict(cause='game_code', explains_percent=own_percent, **({k: own_code[0][k] for k in ('after', 'before')} if own_code else {}))
        thread = own_code[0].get('thread') if own_code else None
        if thread and thread['running_percent'] < 50:
            found.update(cause='unmeasured_wait', note='The game mostly waited here, inside a call that is not measured.')
        return found
    return dict(cause='mixed', note='No single call or stretch of game code explains most stalls.')


def analyse(data, sampler=None):
    """The report body. Ranks what the stalls added to a normal frame, not what is merely big."""
    d = Decoder(data)
    head = d.head
    limit, limit_at_60 = head['stall_ms'] & 0xffff, head['stall_ms'] >> 16
    result = dict(state=[name for i, name in enumerate(STATES) if head['state'] >> i & 1], frames=head['frames'],
                  stalled_frames=head['stall_frames'], loading_frames=head['long_frames'], stall_ms=[limit, head['long_ms']],
                  measured_calls=head['calls'], functions=len(d.names), muted=[n['call'] for n in d.names if n['muted']][:32],
                  errors=head['errors'], lost=dict(sites=head['lost_sites'], depth=head['lost_depth']))
    if head['compared']:  # in no other number here: frame-rate.json says what they showed
        result['frames_left_out_to_compare'] = head['compared']
    if limit_at_60:  # with the frame rate control, a stall at 60 is a shorter one
        result['stall_ms_at_60'] = limit_at_60
    played = head['normal_frames'] + head['stall_frames']
    if not played or not d.rate:
        return dict(result, finding=dict(cause='no_frames', note='No game frame was presented while the profile was on.'))
    normal, stall = average(d, 'normal'), average(d, 'stall')
    times = [(a / 100, b / 100) for a, b in struct.iter_unpack('<HH', d.frame_times())]
    whole = sorted(t[0] for t in times)
    work = sorted(t[1] for t in times if t[0] <= limit)
    result['fps'] = dict(average=played / ((head['normal_whole'] + head['stall_whole']) / d.rate),
                         without_stalls=1000 / normal['whole'] if normal['whole'] else None, loading_excluded=True)
    result['frame_ms'] = dict(median=whole[len(whole) // 2], p95=whole[int(len(whole) * .95)], p99=whole[int(len(whole) * .99)])
    # Work is a frame without its sleeps and without Present: what is left to
    # speed up, and how much room there is for more frames a second.
    if work:
        result['work_ms'] = dict(median=work[len(work) // 2], p95=work[int(len(work) * .95)],
                                 within_16_7_ms_percent=100 * sum(w <= 16.67 for w in work) / len(work))
    result['normal_frame_ms'] = normal
    result['frame_times'] = dict(encoding='zlib+base64, little-endian uint16 pairs, 10 us units: frame, work; oldest first',
                                 count=len(times), data=base64.b64encode(zlib.compress(d.frame_times(), 9)).decode('ascii'))
    sites, stalls = d.sites(), d.stalls()
    short = [s for s in stalls if s['ms'] <= head['long_ms']]
    if short and head['stall_frames'] and head['normal_frames']:
        # A slow step first uses up the frame's sleep, so count that as added time too.
        added = max(.001, stall['whole'] - normal['whole'] + max(0.0, normal['sleep'] - stall['sleep']))
        starts = [d.clock(s['start']) for s in short]
        gaps = [1000 * (b - a) for a, b in zip(starts, starts[1:]) if b > a]
        suspects = sorted((r for r in sites if r['added_ms_per_stall'] >= 2), key=lambda r: -r['added_ms_per_stall'])[:12]
        for row in suspects:
            row['explains_percent'] = min(100.0, 100 * row['added_ms_per_stall'] / added)
        code = {}
        for s in short:
            for g in s['code']:
                if g['ms'] >= 5:
                    start = d.clock(s['start']) + g['at_ms'] / 1000
                    code.setdefault((g['after'], g['before']), []).append((start, start + g['ms'] / 1000))
        own_code = [stretch(k, v, sampler) for k, v in sorted(code.items(), key=lambda kv: -sum(b - a for a, b in kv[1]))[:8]]
        own_percent = max(0.0, min(100.0, 100 * (stall['own_code'] - normal['own_code']) / added))
        result['stall_frame_ms'] = stall
        result['stalls'] = dict(added_ms=added, every_ms=statistics.median(gaps) if gaps else None, own_code_percent=own_percent)
        result['finding'] = name_cause(suspects, own_percent, own_code)
        result['suspects'], result['own_code'] = suspects, own_code
        result['other_threads'] = d.others(short)
        if result['finding'].get('waits') and result['other_threads']:
            result['finding']['worker_call'] = result['other_threads'][0]['call']
        result['recent_stalls'] = [dict({k: v for k, v in s.items() if k != 'start'}, at_s=d.clock(s['start'])) for s in short[-40:]]
    else:
        result['finding'] = dict(cause='no_stalls', note='No frame in play took longer than %d ms%s.' % (limit, ', or %d ms at 60 FPS' % limit_at_60 if limit_at_60 else ''))
    if sampler is not None:
        window = lambda s: (d.clock(s['start']), d.clock(s['start']) + s['ms'] / 1000)
        result['kernel'] = sampler.explain([window(s) for s in short], [window(s) for s in stalls if s['ms'] > head['long_ms']] + d.aparts())
        # A wait is only half an answer. Name who was working in the meantime.
        busy = [r for r in result['kernel'].get('busier_during_stalls', []) if r['name'] != 'game main thread' and r['busier_by'] >= 20]
        if result['finding'].get('waits') and busy:
            result['finding']['busy_meanwhile'] = [r['name'] for r in busy[:3]]
    result['slowest_calls'] = sorted(sites, key=lambda r: -r['max_ms'])[:24]
    result['busiest_calls'] = sorted(sites, key=lambda r: -r['usual_ms_per_frame'])[:24]
    # The game's own code, by the measured call that came before it. The code that moves the
    # characters, for example, follows the last lock of the buffer that it writes to.
    most = {id(r): r for key in ('code_ms_per_frame', 'code_ms_per_stall') for r in sorted(sites, key=lambda r: -r[key])[:12] if r[key] >= .02}
    result['busiest_code'] = [dict(after=r['call'] + ' ' + r['caller'], times=r['calls'], ms_per_frame=r['code_ms_per_frame'], ms_per_stall=r['code_ms_per_stall'])
                              for r in sorted(most.values(), key=lambda r: -max(r['code_ms_per_frame'], r['code_ms_per_stall']))]
    return rounded(result)


class Thread:
    """Cheap repeated reads of one thread's kernel state through open files."""
    def __init__(self, pid):
        self.pid, self.files = pid, {}
        for name in ('schedstat', 'stat', 'syscall', 'wchan'):
            try:
                self.files[name] = os.open('/proc/%d/task/%d/%s' % (pid, pid, name), os.O_RDONLY | os.O_CLOEXEC)
            except OSError:
                pass

    def read(self, name):
        try:
            return os.pread(self.files[name], 512, 0)
        except (KeyError, OSError):
            return b''

    def times(self):
        parts = self.read('schedstat').split()
        return (int(parts[0]), int(parts[1])) if len(parts) == 3 else None

    def place(self):
        parts = self.read('stat').rsplit(b')', 1)[-1].split()
        return (parts[0].decode('ascii', 'replace'), int(parts[36])) if len(parts) > 36 else ('?', 0)

    def close(self):
        for fd in self.files.values():
            os.close(fd)
        self.files = {}


def find_process(name):
    """The busiest of our own processes with this kernel name. Command lines, which
    hold the login, are never read."""
    found = []
    try:
        entries = [e for e in os.listdir('/proc') if e.isdigit()]
    except OSError:
        return None
    for entry in entries:
        try:
            with open('/proc/%s/comm' % entry, 'rb') as stream:
                if stream.read(64).strip() != name[:15].encode():
                    continue
            with open('/proc/%s/stat' % entry, 'rb') as stream:
                parts = stream.read(1024).rsplit(b')', 1)[-1].split()
            found.append((int(parts[11]) + int(parts[12]), int(entry)))
        except (OSError, ValueError, IndexError):
            continue
    return max(found, default=(0, None))[1]


class Crowd:
    """The game's other threads and the processes around it, a few times less often
    than the main thread. Keeps processor time and state, nothing else."""
    # The kernel keeps 15 characters of a name.
    AROUND = {name[:15]: name for name in ('wineserver', 'Xtigervnc', 'x11-frame-bridge', 'xi_map', 'xi_world', 'xi_search', 'xi_connect', 'mariadbd')}
    LIMIT, KEPT = 160, 640  # members read at a time, and members remembered
    THREADS, PROCESSES = 25, 125  # samples between two looks for new ones: one and five seconds

    def __init__(self, pid):
        self.pid, self.at, self.numbered = pid, array('d'), 0
        self.members, self.live, self.fresh, self.known = [], [], [], set()

    @staticmethod
    def comm(folder):
        try:
            with open(folder + '/comm', 'rb') as stream:
                return stream.read(64).strip().decode('ascii', 'replace')
        except OSError:
            return ''

    def add(self, key, folder, label):
        """Read one thread or process from the next sample on."""
        if len(self.live) >= self.LIMIT or len(self.members) >= self.KEPT:
            return
        self.known.add(key)
        try:
            fd = os.open(folder + '/stat', os.O_RDONLY | os.O_CLOEXEC)
        except OSError:
            return
        member = dict(fd=fd, name=label, first=len(self.at), time=array('L'), state=array('B'))
        self.members.append(member)
        self.live.append(member)
        self.fresh.append((member, folder))

    def find_threads(self):
        root = '/proc/%d' % self.pid
        own = self.comm(root)
        # DXVK and others name a thread just after starting it, so look once more.
        for member, folder in self.fresh:
            name = self.comm(folder)
            if member['name'].startswith('game thread') and name != own and NAME.fullmatch(name):
                member['name'] = name
        self.fresh = []
        try:
            tasks = sorted(int(t) for t in os.listdir(root + '/task'))
        except (OSError, ValueError):
            return
        for tid in tasks:
            if ('t', tid) in self.known:
                continue
            folder = '%s/task/%d' % (root, tid)
            name = self.comm(folder)
            if tid == self.pid:
                label = 'game main thread'
            elif name != own and NAME.fullmatch(name):
                label = name
            else:
                self.numbered += 1
                label = 'game thread %d' % self.numbered
            self.add(('t', tid), folder, label)

    def find_processes(self):
        try:
            with open('/proc/%d/status' % self.pid) as stream:
                tracer = next((int(line.split()[1]) for line in stream if line.startswith('TracerPid:')), 0)
            others = [int(e) for e in os.listdir('/proc') if e.isdigit() and int(e) != self.pid]
        except (OSError, ValueError, IndexError):
            return
        for pid in others:
            if ('p', pid) in self.known:
                continue
            folder = '/proc/%d' % pid
            name = self.comm(folder)
            if pid == tracer:
                self.add(('p', pid), folder, 'proot of the game')
            elif name in ('libproot.so', 'proot'):
                self.add(('p', pid), folder, 'proot, other')
            elif name.endswith('ranger.lsb'):
                self.add(('p', pid), folder, 'launcher app')
            elif name in self.AROUND:
                self.add(('p', pid), folder, self.AROUND[name])
            else:
                self.known.add(('p', pid))

    def sample(self, now):
        if len(self.at) % self.THREADS == 0:
            self.find_threads()
        if len(self.at) % self.PROCESSES == 0:
            self.find_processes()
        ended = False
        for member in self.live:
            try:
                parts = os.pread(member['fd'], 512, 0).rsplit(b')', 1)[-1].split()
                used, state = int(parts[11]) + int(parts[12]), parts[0][0]
            except (OSError, ValueError, IndexError):  # it ended: what was seen of it stays
                os.close(member['fd'])
                member['fd'], ended = None, True
                continue
            member['time'].append(used)
            member['state'].append(state)
        if ended:
            self.live = [m for m in self.live if m['fd'] is not None]
        self.at.append(now)

    def explain(self, mark):
        """Members that are busier during stalls than otherwise, most changed first."""
        hertz, rows, count = os.sysconf('SC_CLK_TCK'), [], len(self.at)
        special = {1: [], 2: []}  # stalls and loading; everything else follows from the totals
        for j in range(1, count):
            kind = mark((self.at[j - 1] + self.at[j]) / 2)
            if kind:
                special[kind].append(j)
        for member in list(self.members):
            time_, state, first = member['time'], member['state'], member['first']
            last = min(count, first + len(time_)) - 1

            def part(chosen):
                chosen = [j for j in chosen if first < j <= last]
                return (sum(self.at[j] - self.at[j - 1] for j in chosen), sum(time_[j - first] - time_[j - first - 1] for j in chosen),
                        sum(state[j - first] in b'RDt' for j in chosen), len(chosen))
            stalls, loading = part(special[1]), part(special[2])
            seen = state.tobytes()[1:last - first + 1]
            total = (self.at[last] - self.at[first], time_[last - first] - time_[0], sum(seen.count(c) for c in b'RDt'), len(seen)) if seen else (0, 0, 0, 0)
            others = tuple(t - a - b for t, a, b in zip(total, stalls, loading))
            if stalls[3] < 5 or others[3] < 5 or stalls[0] <= 0 or others[0] <= 0:
                continue
            row = dict(name=member['name'], states={chr(c): sum(state[j - first] == c for j in special[1] if first < j <= last) for c in b'RDt'}, **{when: dict(cpu_percent=100 * used / hertz / seconds, active_percent=100 * active / samples)
                       for when, (seconds, used, active, samples) in (('during_stalls', stalls), ('other_frames', others))})
            row['busier_by'] = max(row['during_stalls'][k] - row['other_frames'][k] for k in ('cpu_percent', 'active_percent'))
            if row['busier_by'] >= 2:
                rows.append(row)
        return sorted(rows, key=lambda r: -r['busier_by'])[:12]

    def close(self):
        for member in self.live:
            os.close(member['fd'])
            member['fd'] = None
        self.live = []


class Sampler(threading.Thread):
    """Samples the game's main thread, and the map server's, many times a second."""
    LIMIT, INTERVAL, CROWD = 90000, .008, 5  # CROWD: every fifth sample looks around

    def __init__(self, loader, interval=INTERVAL, around=True):
        super().__init__(daemon=True, name='frame-profile')
        self.loader, self.interval, self.around, self.stopping = loader, interval, around, threading.Event()
        self.crowd = None
        self.at, self.run_ns, self.wait_ns = array('d'), array('Q'), array('Q')
        self.state, self.cpu, self.call, self.wait_name = array('B'), array('B'), array('h'), array('H')
        self.server_run, self.server_cpu = array('Q'), array('B')
        self.names, self.error = [''], ''
        self.server_seen = False

    @staticmethod
    def now():
        # Wine's QueryPerformanceCounter uses the raw monotonic clock on Linux.
        return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)

    def run(self):
        try:
            while not self.stopping.wait(.5):
                pid = find_process(self.loader)
                if pid is None:
                    continue
                self.clear()
                if self.follow(pid) or len(self.at) >= 100:
                    return  # done, or the game ended; anything shorter was a helper process
        except Exception as error:  # keep the samples taken so far
            self.error = type(error).__name__

    def clear(self):
        for column in (self.at, self.run_ns, self.wait_ns, self.state, self.cpu, self.call, self.wait_name, self.server_run, self.server_cpu):
            del column[:]

    def follow(self, pid):
        """Samples one process. False if it ended before the profile did."""
        game, server = Thread(pid), None
        self.crowd = Crowd(pid) if self.around else None
        try:
            other = find_process('xi_map')
            if other:
                server = Thread(other)
                self.server_seen = server.times() is not None
            while len(self.at) < self.LIMIT and not self.stopping.wait(self.interval):
                if not self.sample(game, server):
                    return False
                if self.crowd is not None and len(self.at) % self.CROWD == 0:
                    self.crowd.sample(self.at[-1])
            return True
        finally:
            if self.crowd is not None:
                self.crowd.close()
            for thread in (game, server):
                if thread is not None:
                    thread.close()

    def sample(self, game, server):
        times = game.times()
        if times is None:
            return False
        state, cpu = game.place()
        number, name = -1, 0
        if state != 'R':
            first = game.read('syscall').split(b' ', 1)[0]
            number = int(first) if first.isdigit() and int(first) < 1024 else -1
            wait = game.read('wchan').decode('ascii', 'replace').strip()
            if re.fullmatch(r'[A-Za-z0-9_.]{2,40}', wait):
                if wait not in self.names and len(self.names) < 512:
                    self.names.append(wait)
                name = self.names.index(wait) if wait in self.names else 0
        self.run_ns.append(times[0]); self.wait_ns.append(times[1])
        self.state.append(ord(state[0]) & 255); self.cpu.append(cpu & 255)
        self.call.append(number); self.wait_name.append(name)
        theirs = server.times() if server is not None else None
        self.server_run.append(theirs[0] if theirs else 0)
        self.server_cpu.append(server.place()[1] & 255 if theirs else 255)
        self.at.append(self.now())  # last, so a reader never sees a half-written row
        return True

    def explain(self, windows, loading=()):
        count = len(self.at)
        if count < 100:
            return dict(available=False, samples=count, reason=self.error or 'the game thread was not sampled')
        inside = bytearray(count)
        for mark, spans in ((2, loading), (1, windows)):
            for start, end in spans:
                low, high = self.first(start, count), self.first(end, count)
                for i in range(low, min(high + 1, count)):
                    inside[i] = mark
        report = dict(available=True, error=self.error or None, samples=count, sample_ms=1000 * (self.at[count - 1] - self.at[0]) / (count - 1), server_sampled=self.server_seen)
        for key, wanted in (('during_stalls', 1), ('other_frames', 0)):
            chosen = [i for i in range(1, count) if inside[i] == wanted]
            wall = sum(self.at[i] - self.at[i - 1] for i in chosen)
            if len(chosen) < 5 or wall <= 0:
                continue
            running = sum(self.run_ns[i] - self.run_ns[i - 1] for i in chosen) / 1e9
            queued = sum(self.wait_ns[i] - self.wait_ns[i - 1] for i in chosen) / 1e9
            states = Counter(chr(self.state[i]) for i in chosen)
            calls = Counter(self.label(self.call[i]) for i in chosen if self.call[i] >= 0)
            waits = Counter(self.names[self.wait_name[i]] for i in chosen if self.wait_name[i])
            # Outside a system call, a stop is a signal: PRoot sees every one before the game does.
            stops = Counter(self.label(self.call[i]) if self.call[i] >= 0 else 'signal' for i in chosen if self.state[i] == ord('t'))
            row = dict(samples=len(chosen), running_percent=100 * running / wall, waiting_for_cpu_percent=100 * queued / wall,
                       blocked_percent=max(0.0, 100 * (wall - running - queued) / wall),
                       # 't' is a ptrace stop: PRoot was handling one of its system calls.
                       stopped_by_proot_percent=100 * states.get('t', 0) / len(chosen), stopped_in=dict(stops.most_common(8)),
                       disk_wait_percent=100 * states.get('D', 0) / len(chosen),
                       system_calls={k: v for k, v in calls.most_common(8)}, kernel_waits={k: v for k, v in waits.most_common(8)},
                       cpus={str(k): v for k, v in Counter(self.cpu[i] for i in chosen).most_common(8)})
            if self.server_seen:
                row['server_running_percent'] = 100 * sum(self.server_run[i] - self.server_run[i - 1] for i in chosen) / 1e9 / wall
                row['same_cpu_as_server_percent'] = 100 * sum(self.cpu[i] == self.server_cpu[i] for i in chosen) / len(chosen)
            report[key] = row
        if self.crowd is not None and len(windows):
            report['busier_during_stalls'] = self.crowd.explain(lambda moment: inside[min(self.first(moment, count), count - 1)])
        return report

    def during(self, spans):
        """What the game's main thread did at the samples inside some short spans of time."""
        count = len(self.at)
        chosen = [i for start, end in spans for i in range(self.first(start, count), self.first(end, count))]
        if len(chosen) < 20:
            return None  # too few to tell
        states = Counter(chr(self.state[i]) for i in chosen)
        calls = Counter(self.label(self.call[i]) for i in chosen if self.call[i] >= 0)
        waits = Counter(self.names[self.wait_name[i]] for i in chosen if self.wait_name[i])
        return dict(samples=len(chosen), running_percent=100 * states.get('R', 0) / len(chosen), stopped_by_proot_percent=100 * states.get('t', 0) / len(chosen),
                    system_calls=dict(calls.most_common(5)), kernel_waits=dict(waits.most_common(5)))

    @staticmethod
    def label(number):
        return SYSCALLS.get(number, 'syscall_%d' % number) if platform.machine() == 'aarch64' else 'syscall_%d' % number

    def first(self, moment, count):
        low, high = 0, count
        while low < high:
            middle = (low + high) // 2
            if self.at[middle] < moment:
                low = middle + 1
            else:
                high = middle
        return low

    def stop(self):
        self.stopping.set()
        if self.is_alive():
            self.join(2)


class FrameProfile:
    """One launch. Never raises: a diagnostic must not stop the game."""
    INTERVAL = 30

    def __init__(self, session, folder=Path('/session'), logs=Path('/logs')):
        self.session, self.path, self.output = session, folder / 'frame-profile.bin', logs / 'frame-profile.json'
        # usable: None before the launch, True while the shared file is in use.
        self.sampler, self.usable, self.written, self.pause, self.reported = None, None, float('-inf'), self.INTERVAL, False
        self.note('not_started', 'The game was not started.')

    def note(self, cause, text):
        self.write(dict(finding=dict(cause=cause, note=text)))

    def unavailable(self, reason):
        self.usable = False
        self.note('unavailable', reason)

    def prepare(self):
        """Create the shared file at full size; the game side never creates or grows one.
        Returns the environment that points the game at it."""
        if self.usable is False:
            return {}
        try:
            self.path.unlink(missing_ok=True)
            with open(self.path, 'xb') as stream:
                stream.truncate(SIZE)
        except OSError as error:
            self.unavailable('The shared report could not be created (%s).' % type(error).__name__)
            return {}
        self.usable = True
        self.note('waiting', 'The game has not shown a frame yet.')
        return {'LSB_FRAME_PROFILE': 'Z:' + str(self.path).replace('/', '\\')}

    def started(self, loader, accelerated=True):
        """Without PRoot's syscall filter, every read here stops the tracer that the
        game waits for too. Then sample the main thread only, and less often."""
        if self.usable:
            self.written = time.monotonic()
            self.sampler = Sampler(loader, *(() if accelerated else (.025, False)))
            self.sampler.start()

    def write(self, body):
        report = dict(format=1, session_id=self.session, policy='fixed_metadata_only', **body)
        try:
            temporary = self.output.with_suffix('.new')
            temporary.write_text(json.dumps(report) + '\n')
            temporary.replace(self.output)
        except OSError:
            pass

    def update(self):
        """A game that was killed in the middle of a copy keeps its last good report."""
        try:
            data = snapshot(self.path)
            if data is not None:
                self.write(analyse(data, self.sampler))
                self.reported = True
            elif not self.reported:
                self.note('not_loaded', 'The profiler did not start inside the game.')
        except Exception as error:  # a damaged report must not end a game session
            if not self.reported:
                self.note('unreadable', type(error).__name__)

    def poll(self):
        """Keep a recent report on disk, so an export during play or a killed app still has one."""
        started = time.monotonic()
        if self.usable and started - self.written >= self.pause:
            self.update()
            self.written = time.monotonic()
            # A long session takes longer to sum up. Never spend more than a twentieth on it.
            self.pause = max(self.INTERVAL, 20 * (self.written - started))

    def finish(self):
        if not self.usable:
            return
        self.usable = False
        if self.sampler is not None:
            self.sampler.stop()
        self.update()
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
