"""New versions: look, download through install.sh, and change over when everything is complete."""
import os
import re
import time
import urllib.error
import urllib.request

from . import host, store

RELEASE = os.environ.get('LSB_RELEASE') or 'https://github.com/Russianranger/lsb-android/releases/download/steam-deck'


def parse(text):
    """The list of files that a version consists of, as install.sh reads it."""
    lines = text.splitlines()
    if not lines or lines[0] != 'lsb-deck 1':
        raise ValueError('The new version needs a newer installer. Download install.sh again.')
    parts = {}
    for line in lines[1:]:
        words = line.split()
        if len(words) == 6 and words[0] in ('app', 'runtime', 'wine', 'world') and re.fullmatch(r'[A-Za-z0-9._-]+', words[1]):
            parts[words[0]] = dict(id=words[1], bytes=int(words[3]))
    if len(parts) != 4:
        raise ValueError('The list of files is incomplete')
    return parts


def order(version):
    return [int(number) for number in re.findall(r'\d+', version)]


def installed():
    """What this version uses already."""
    return {line.split()[1] for line in (store.APP / 'components.txt').read_text().splitlines() if len(line.split()) > 1}


def look(current):
    """The newer version and the size of its download, or None."""
    try:
        with urllib.request.urlopen(urllib.request.Request(RELEASE + '/components.txt', headers={'User-Agent': 'lsb-deck'}), timeout=20) as answer:
            parts = parse(answer.read(65536).decode())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ValueError('No version for the Steam Deck has been published yet.') from None
        raise ValueError(f'GitHub answered with an error ({error.code}). Try again later.') from None
    except urllib.error.URLError:
        raise ValueError('GitHub could not be reached. Is the Deck online?') from None
    version = parts['app']['id']
    if order(version) <= order(current):
        return None
    have = installed()
    return dict(version=version, bytes=sum(part['bytes'] for part in parts.values() if part['id'] not in have))


def install(report):
    """install.sh does the work beside the present version. Nothing changes until all of it is there."""
    progress = host.RUN / 'update.txt'
    progress.unlink(missing_ok=True)
    host.send('update')
    text, fraction, began = 'Getting the list of files', None, time.monotonic()
    while True:
        lines = progress.read_text(errors='replace').splitlines() if progress.exists() else []
        for line in lines:
            word, _, rest = line.partition(' ')
            if word == 'say':
                text, fraction = rest, None
            elif word == 'percent' and rest.isdigit():
                fraction = min(1, int(rest) / 100)
        last = lines[-1] if lines else ''
        if last.startswith('exit '):
            if last != 'exit 0':
                raise RuntimeError(next((line[6:] for line in lines if line.startswith('error ')), 'The update stopped. The present version stays.'))
            return
        if not lines and time.monotonic() - began > 30:
            raise RuntimeError('The installer did not start')
        report(text, fraction)
        time.sleep(.2)


def previous():
    """The version that install.sh kept beside this one."""
    return host.ask('previous', 5)
