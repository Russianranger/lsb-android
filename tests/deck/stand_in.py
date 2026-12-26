#!/usr/bin/env python3
"""Make a stand-in for an installed PlayOnline and Final Fantasy XI, and a backup as LSB Android writes it.

    stand_in.py client <folder>                        the installation
    stand_in.py backup <client folder> <world.sql> <zip>   a complete session backup with it

Needs `python3 scripts/build-launcher.py --tests` first. Nothing in it comes from Square Enix.
"""
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / 'out/windows-tests'


def loader():
    target = TESTS / 'deck-stand-in.exe'
    source = ROOT / 'tests/deck/stand-in-loader.c'
    if not target.exists() or target.stat().st_mtime < source.stat().st_mtime:
        compiler = shutil.which('i686-w64-mingw32-gcc') or shutil.which('i686-w64-mingw32-gcc-posix')
        subprocess.run([compiler, '-std=c11', '-Os', '-Wall', '-static', '-municode', '-mconsole', '-s', str(source), '-o', str(target),
                        '-ld3d8', '-lws2_32', '-ladvapi32', '-luser32'], check=True)
    return target


def client(folder):
    folder = Path(folder)
    pol, game = folder / 'SquareEnix/PlayOnlineViewer', folder / 'SquareEnix/FINAL FANTASY XI'
    for path in (pol / 'viewer/com', pol / 'usr/all', game / 'ROM/0', game / 'ToolsUS', game / 'USER/1a2b'):
        path.mkdir(parents=True, exist_ok=True)
    stub = TESTS / 'client-com-stub.dll'
    for path in (pol / 'viewer/com/polcore.dll', game / 'FFXi.dll', game / 'FFXiMain.dll'):
        shutil.copyfile(stub, path)
    shutil.copyfile(TESTS / 'loader-stub.exe', pol / 'pol.exe')
    shutil.copyfile(loader(), pol / 'xiloader.exe')
    (game / 'patch.ver').write_text('30260904_1\n')
    (game / 'USER/1a2b/mcr0.dat').write_bytes(b'my macros' * 40)
    for number in range(40):
        (game / f'ROM/0/{number}.DAT').write_bytes(hashlib.sha256(str(number).encode()).digest() * 4096)
    for name in ('FTABLE.DAT', 'VTABLE.DAT'):
        (game / name).write_bytes(bytes(1024))


def backup(source, dump, target):
    """The record stream of core/SessionArchive.java, with the parts that a real one has."""
    generation, world = str(uuid.uuid4()), str(uuid.uuid4())
    state = 'files/server-runtime/state/'
    files = {f'files/rt/clients/{generation}/client/' + path.relative_to(source).as_posix(): path.read_bytes() for path in sorted(Path(source).rglob('*')) if path.is_file()}
    files['files/rt/clients/state.properties'] = f'current={generation}\n'.encode()
    files[f'files/rt/clients/{generation}/metadata.properties'] = ('region=US\npol=SquareEnix/PlayOnlineViewer\ncore=SquareEnix/PlayOnlineViewer/viewer/com/polcore.dll\n'
                                                                'game=SquareEnix/FINAL\\ FANTASY\\ XI\nloader=SquareEnix/PlayOnlineViewer/xiloader.exe\n').encode()
    files['files/rt/root/usr/bin/box64'] = b'\x7fELF not for a Deck' * 1000
    files[state + 'active.json'] = json.dumps(dict(current=world, previous=None)).encode()
    files[state + f'generations/{world}/deployment.json'] = json.dumps(dict(database='xidb', accounts=1, characters=1, expected_client='30260904_1', build=dict(solo_world=7))).encode()
    files[state + 'export.sql'] = Path(dump).read_bytes()
    stream, digest, entries, total = io.BytesIO(), hashlib.sha256(), 0, 0

    def put(data):
        digest.update(data)
        stream.write(data)
    text = lambda value: struct.pack('>i', len(value.encode())) + value.encode()
    for name, data in files.items():
        put(b'\x02' + text(name) + struct.pack('>iq', 0o600, 0) + struct.pack('>q', len(data)) + data)
        put(hashlib.sha256(data).digest())
        entries += 1
        total += len(data)
    put(b'\0')
    meta = json.dumps(dict(preferences=dict(quick_login=dict(account=dict(value='decktest'))))).encode()
    header = struct.pack('>iii', 0x4c534253, 1, 2) + b''.join(text(value) for value in ('files', 'a', 'b', 'managed', 'c', 'd')) + struct.pack('>i', len(meta)) + meta
    footer = struct.pack('>iiqq', 0x4c534253, 1, entries, total) + hashlib.sha256(header).digest() + digest.digest()
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for name, data in (('header', header), ('files', stream.getvalue()), ('complete', footer)):
            archive.writestr(f'lsb-complete-session-v1/{name}.bin', data)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'client':
        client(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'backup':
        backup(*sys.argv[2:])
    else:
        sys.exit(__doc__)
