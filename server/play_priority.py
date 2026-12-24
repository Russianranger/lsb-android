"""Keep the loaded server out of the game's way on one handheld.

The managed server and the game share the same processor. While both want a
core, Android has no reason to prefer the game. Once the server is ready, all of
its threads get a lower priority and leave the fastest cores to the game.
Loading keeps full speed, and nothing is changed for a chip without fast cores.
"""
import os
from pathlib import Path

NICE = 10
GAME_CORES = 3     # the game's main thread, the graphics worker and the translator's busiest helper
SERVER_CORES = 3   # never squeeze the server onto fewer than this
CPUS = Path('/sys/devices/system/cpu')


def speeds(cpus, folder=CPUS):
    """Relative speed of every core, or None where the kernel does not say."""
    for name in ('cpu_capacity', 'cpufreq/cpuinfo_max_freq'):
        try:
            return {cpu: int((folder / f'cpu{cpu}' / name).read_text()) for cpu in cpus}
        except (OSError, ValueError):
            continue
    return None


def server_cores(speed):
    """All cores except the fastest ones. None if there is nothing to gain."""
    if not speed or len(speed) < GAME_CORES + SERVER_CORES or len(set(speed.values())) == 1:
        return None
    fastest_first = sorted(speed, key=lambda cpu: (-speed[cpu], -cpu))
    return set(fastest_first[GAME_CORES:])


def threads(pid):
    try:
        return {int(name) for name in os.listdir(f'/proc/{int(pid)}/task')}
    except OSError:
        return set()


def tracer():
    """The server's own PRoot, which works for these processes. Zero without one."""
    try:
        for line in Path('/proc/self/status').read_text().splitlines():
            if line.startswith('TracerPid:'):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 0


def apply(pids, folder=CPUS):
    """Lower every thread of these processes; later threads inherit from them."""
    allowed = os.sched_getaffinity(0)
    cores = server_cores(speeds(allowed, folder))
    done, failed = set(), 0
    for pid in [*pids, *filter(None, [tracer()])]:
        for _ in range(4):  # a thread can start while this walks the list
            fresh = threads(pid) - done
            if not fresh:
                break
            for thread in fresh:
                done.add(thread)
                try:
                    os.setpriority(os.PRIO_PROCESS, thread, NICE)
                    if cores:
                        os.sched_setaffinity(thread, cores)
                except ProcessLookupError:
                    pass
                except OSError:
                    failed += 1
    return dict(requested=True, nice=NICE, threads=len(done), failed=failed,
                server_cores=sorted(cores or ()), game_cores=sorted(allowed - cores) if cores else [])
