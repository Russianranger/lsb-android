"""Does a character stay in the world when the Deck sleeps? sleep.py <installation> <wakes> <hours of each sleep>

Linux keeps the monotonic clock still during sleep and moves only the wall clock. So every server process is frozen for a
moment, the wall clock jumps ahead (wake.c, loaded into them by sleep.sh), and all carry on. The game was asleep too: its
next packet comes when the rest of its own interval is over. The character is lost if the map server deletes its session
before that packet arrives.
"""
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from player import Player, database  # noqa: E402

folder, wakes, hours = Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
wake, period = folder / 'data/world/tmp/wake', .4
source = next(path for path in (folder / 'lib').iterdir() if path.name.startswith('world-'))
ask = database(folder / 'data', [str(folder / 'lsb'), 'shell', 'launcher'])


def servers():
    return [int(line) for line in subprocess.run(['pgrep', '-u', str(os.getuid()), '-x', 'xi_map|xi_world|xi_connect|xi_search|xi_profile|mariadbd'], capture_output=True, text=True).stdout.split()]


def enter():
    player = Player(source, 'tester', 'My Pass_1', ask, period=period)
    while ask('SELECT 1 FROM accounts_sessions'):
        time.sleep(1)
    player.enter()
    play(player, 2)
    return player


def play(player, seconds):
    """Send what the game sends, in its rhythm. Returns how long until the next packet is due."""
    end = due = time.monotonic()
    end += seconds
    while True:
        player.beat()
        player.drain()
        due += period
        if due >= end:
            time.sleep(max(0, end - time.monotonic()))
            return due - end
        time.sleep(max(0, due - time.monotonic()))


moved, lost = 0, 0
player = enter()
print('signed in; replies so far:', player.received, flush=True)
for number in range(1, wakes + 1):
    rest = play(player, 2 + random.random() * 5)   # sleep starts anywhere in the server's five-second cycle
    moved += hours * 3600
    wake.with_suffix('.new').write_text(str(int(moved)))
    frozen = servers()
    for process in frozen:
        os.kill(process, signal.SIGSTOP)
    wake.with_suffix('.new').replace(wake)
    for process in frozen:
        os.kill(process, signal.SIGCONT)
    time.sleep(rest)
    before = player.received
    play(player, 5.5)
    stayed = player.there() and player.received > before + 2
    print(f'wake {number}: ' + ('still in the world' if stayed else 'signed out'), flush=True)
    if not stayed:
        lost += 1
        player = enter()
print(f'{lost} of {wakes} wakes after {hours:g} hours of sleep signed the character out')
sys.exit(1 if lost else 0)
