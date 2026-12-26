"""Read a complete session backup made by LSB Android and keep what a Steam Deck can use.

The archive is one ZIP with a binary record stream (core/SessionArchive.java). It also
holds two ARM64 Linux systems, ARM64 server programs and translated Wine prefixes. Those
are skipped. Kept: the game files with their USER settings, the database dump that the
export made after a clean shutdown, the deployment receipt, solo rules and app settings.
Nothing is written outside the destination, and nothing is kept until every checksum passed.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import struct
import zipfile

HEADER = 'lsb-complete-session-v1/header.bin'
DATA = 'lsb-complete-session-v1/files.bin'
FOOTER = 'lsb-complete-session-v1/complete.bin'
MAGIC, VERSION = 0x4c534253, 1
DIRECTORY, REGULAR, SYMLINK, HARDLINK = 1, 2, 3, 4
MAX_TEXT, BLOCK = 16384, 1 << 20
UUID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
STATE = 'files/server-runtime/state/'
SMALL = {STATE + 'active.json', STATE + 'solo-rules.json', 'files/rt/clients/state.properties'}


class Reader:
    """Counts and hashes every byte of the record stream, exactly like the writer."""
    def __init__(self, stream):
        self.stream, self.digest = stream, hashlib.sha256()

    def take(self, count):
        data = self.stream.read(count)
        if len(data) != count:
            raise ValueError('The backup is incomplete')
        self.digest.update(data)
        return data

    def number(self, layout):
        return struct.unpack(layout, self.take(struct.calcsize(layout)))[0]

    def text(self):
        count = self.number('>i')
        if not 0 <= count <= MAX_TEXT:
            raise ValueError('The backup has an invalid name')
        return self.take(count).decode('utf-8')


def safe(name):
    parts = name.split('/')
    if parts[0] not in ('files', 'managed') or any(p in ('', '.', '..') for p in parts) or '\0' in name:
        raise ValueError('The backup has an unsafe path')
    return name


def header(raw):
    reader = Reader(io.BytesIO(raw))
    if reader.number('>i') != MAGIC or reader.number('>i') != VERSION or reader.number('>i') != 2:
        raise ValueError('This is not a complete session backup from LSB Android')
    for _ in range(2):
        reader.text(), reader.text(), reader.text()
    return json.loads(reader.take(reader.number('>i')))


def walk(archive, select, progress=lambda done, total: None):
    """Call select(name, size) for each file; it returns a writer or None. progress() counts the archive's bytes."""
    with zipfile.ZipFile(archive) as z:
        if z.namelist() != [HEADER, DATA, FOOTER]:
            raise ValueError('This is not a complete session backup from LSB Android')
        raw = z.read(HEADER)
        meta = header(raw)
        entries = total = moved = 0
        whole = z.getinfo(DATA).file_size
        with z.open(DATA) as stream:
            reader = Reader(stream)
            while (kind := reader.take(1)[0]) != 0:
                name = safe(reader.text())
                reader.number('>i'), reader.number('>q')
                entries += 1
                if kind == REGULAR:
                    size = reader.number('>q')
                    if size < 0:
                        raise ValueError('The backup has an invalid file size')
                    out, checksum, left = select(name, size), hashlib.sha256(), size
                    try:
                        while left:
                            block = reader.take(min(BLOCK, left))
                            checksum.update(block)
                            left -= len(block)
                            moved += len(block)
                            progress(moved, whole)
                            if out:
                                out.write(block)
                    finally:
                        if out:
                            out.close()
                    if reader.take(32) != checksum.digest():
                        raise ValueError('Checksum failed: ' + name)
                    total += size
                elif kind in (SYMLINK, HARDLINK):
                    reader.text()
                elif kind != DIRECTORY:
                    raise ValueError('The backup has an unsupported entry')
            payload = reader.digest.digest()
        footer = z.read(FOOTER)
    if footer != struct.pack('>iiqq', MAGIC, VERSION, entries, total) + hashlib.sha256(raw).digest() + payload:
        raise ValueError('The backup did not pass its final check')
    return meta


class Keep(io.BytesIO):
    def __init__(self, store, name):
        super().__init__()
        self.store, self.name = store, name

    def close(self):
        self.store[self.name] = self.getvalue()
        super().close()


def plan(archive, progress=lambda done, total: None):
    """First pass: verify everything and learn which world and client are active."""
    small, sizes = {}, {}

    def select(name, size):
        sizes[name] = size
        wanted = name in SMALL or re.fullmatch(STATE + 'generations/' + UUID + '/deployment.json', name) \
            or re.fullmatch('files/rt/clients/' + UUID + '/metadata.properties', name)
        return Keep(small, name) if wanted and size < 1 << 20 else None

    meta = walk(archive, select, progress)
    properties = lambda name: dict(re.findall(r'^([\w.]+)=(.*)$', small.get(name, b'').decode('latin-1'), re.M))
    world = json.loads(small.get(STATE + 'active.json', b'{}')).get('current')
    client = properties('files/rt/clients/state.properties').get('current')
    for value in (world, client):
        if value and not re.fullmatch(UUID, value):
            raise ValueError('The backup names an invalid generation')
    deployment = json.loads(small.get(STATE + f'generations/{world}/deployment.json', b'{}')) if world else {}
    return dict(meta=meta, small=small, sizes=sizes, world=world, client=client, deployment=deployment,
                client_info=properties(f'files/rt/clients/{client}/metadata.properties') if client else {})


def extract(archive, target, report=lambda text, fraction: None, game_files=True, maps=()):
    """maps names the folders of map files that this version needs. The app keeps them in the same form."""
    target = Path(target)
    if target.exists() and any(target.iterdir()):
        raise ValueError('Choose an empty destination')
    found = plan(archive, lambda done, total: report('Checking the backup', done / max(1, total)))
    prefix = f"files/rt/clients/{found['client']}/client/" if found['client'] and game_files else None
    dump, cache = STATE + 'export.sql', STATE + 'mesh-cache/'
    folders = tuple(cache + name + '/' for name in maps)
    keep = {n: s for n, s in found['sizes'].items() if n == dump or (prefix and n.startswith(prefix)) or (folders and n.startswith(folders))}
    target.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target).free < sum(keep.values()) + (1 << 30):
        raise ValueError(f"Not enough free space. The game files and the world need {(sum(keep.values()) >> 30) + 2} GB.")

    def select(name, size):
        if name not in keep:
            return None
        path = target / ('world.sql' if name == dump else 'mesh-cache/' + name[len(cache):] if name.startswith(cache) else 'client/' + name[len(prefix):])
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open('xb')

    try:
        walk(archive, select, lambda done, total: report('Copying the game files and the world' if game_files else 'Copying the world', done / max(1, total)))
    except BaseException:
        shutil.rmtree(target)
        raise
    prefs = found['meta'].get('preferences', {})
    value = lambda group, key: prefs.get(group, {}).get(key, {}).get('value')
    receipt = dict(format=1, database=found['deployment'].get('database'), accounts=found['deployment'].get('accounts'),
                   characters=found['deployment'].get('characters'), expected_client=found['deployment'].get('expected_client'),
                   source=found['deployment'].get('selected_source'), solo_world=(found['deployment'].get('build') or {}).get('solo_world'),
                   solo_rules=json.loads(found['small'].get(STATE + 'solo-rules.json', b'{}')).get('values'),
                   client={k: found['client_info'].get(k) for k in ('region', 'pol', 'core', 'game', 'loader')},
                   saved_login=bool(value('quick_login', 'account')),
                   files=len(keep), bytes=sum(keep.values()), skipped_bytes=sum(found['sizes'].values()) - sum(keep.values()))
    (target / 'import.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt

