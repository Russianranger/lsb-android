"""Where things are, and small files that are always complete: written beside the old one, then swapped."""
import json
import os
from pathlib import Path
import shutil

DATA, APP = Path('/data'), Path('/opt/lsb-deck')
WORLD, GAME, BACKUPS, LAUNCHER = DATA / 'world', DATA / 'game', DATA / 'backups', DATA / 'launcher'
STATE = WORLD / 'state'
BUILD = Path('/opt/lsb-world')

DEFAULTS = dict(
    account='', password='',            # for the world on this device, never for PlayOnline
    keep_world=True,                    # stay ready while the launcher is open
    autoplay=False,                     # start the game when the launcher opens
    checkpoint_keep=5, checkpoint_days=1,
    display='windowed800sharp', frame_rate='client', dxvk='2.5.3', audio=True, fps=False,
    controller='xbox', rumble=True, menu_size='',
    chord='rb',
    startup_trace=False, frame_profile=False,
)


def read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {} if default is None else default


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.new')
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        json.dump(value, output, indent=2)
        output.flush()
        os.fsync(output.fileno())
    pending.replace(path)


class Settings:
    path = LAUNCHER / 'settings.json'

    def __init__(self):
        saved = read(self.path)
        self.values = {**DEFAULTS, **{key: value for key, value in saved.items() if key in DEFAULTS and type(value) is type(DEFAULTS[key])}}

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self.values[key] != value:
            self.values[key] = value
            write(self.path, self.values)


def folder_size(path, seen=None):
    """Bytes in a folder. A file with two names counts once, also over several calls with the same set."""
    total, seen = 0, set() if seen is None else seen
    for folder, _, files in os.walk(path):
        for name in files:
            try:
                facts = os.lstat(os.path.join(folder, name))
            except OSError:
                continue
            if facts.st_nlink > 1:
                if (facts.st_dev, facts.st_ino) in seen:
                    continue
                seen.add((facts.st_dev, facts.st_ino))
            total += facts.st_size
    return total


def present(folder):
    """A folder with something in it."""
    try:
        return any(Path(folder).iterdir())
    except OSError:
        return False


def free_space(path=DATA):
    return shutil.disk_usage(path).free


def remove(path):
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
