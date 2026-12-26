#!/usr/bin/env python3
"""Make a stand-in for an installed PlayOnline and Final Fantasy XI, and a backup as LSB Android writes it.

    stand_in.py client <folder>                        the installation
    stand_in.py backup <client folder> <world.sql> <zip> [<folder with the app's map cache>]
                                                       a complete session backup with it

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
                        '-ld3d8', '-lws2_32', '-ladvapi32', '-luser32', '-lm'], check=True)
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


def backup(source, dump, target, maps=None):
    """The record stream of core/SessionArchive.java, with the parts that a real one has.

    maps is a folder with the app's map cache: navmeshes-<commit> and ximeshes-<commit>."""
    generation, world = str(uuid.uuid4()), str(uuid.uuid4())
    state = 'files/server-runtime/state/'
    files = {f'files/rt/clients/{generation}/client/' + path.relative_to(source).as_posix(): path for path in sorted(Path(source).rglob('*')) if path.is_file()}
    files['files/rt/clients/state.properties'] = f'current={generation}\n'.encode()
    files[f'files/rt/clients/{generation}/metadata.properties'] = ('region=US\npol=SquareEnix/PlayOnlineViewer\ncore=SquareEnix/PlayOnlineViewer/viewer/com/polcore.dll\n'
                                                                'game=SquareEnix/FINAL\\ FANTASY\\ XI\nloader=SquareEnix/PlayOnlineViewer/xiloader.exe\n').encode()
    files['files/rt/root/usr/bin/box64'] = b'\x7fELF not for a Deck' * 1000
    files[state + 'active.json'] = json.dumps(dict(current=world, previous=None)).encode()
    files[state + f'generations/{world}/deployment.json'] = json.dumps(dict(database='xidb', accounts=1, characters=1, expected_client='30260904_1', build=dict(solo_world=7))).encode()
    files[state + f'generations/{world}/server/xi_map'] = b'\x7fELF not for a Deck' * 1000
    files[state + 'export.sql'] = Path(dump)
    for path in sorted(Path(maps).rglob('*')) if maps else ():
        if path.is_file():
            files[state + 'mesh-cache/' + path.relative_to(maps).as_posix()] = path
    text = lambda value: struct.pack('>i', len(value.encode())) + value.encode()
    meta = json.dumps(dict(preferences=dict(quick_login=dict(account=dict(value='decktest'))))).encode()
    header = struct.pack('>iii', 0x4c534253, 1, 2) + b''.join(text(value) for value in ('files', 'a', 'b', 'managed', 'c', 'd')) + struct.pack('>i', len(meta)) + meta
    digest, total = hashlib.sha256(), 0
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        archive.writestr('lsb-complete-session-v1/header.bin', header)
        with archive.open('lsb-complete-session-v1/files.bin', 'w', force_zip64=True) as stream:
            def put(data):
                digest.update(data)
                stream.write(data)
            for name, content in files.items():
                size, checksum = len(content) if isinstance(content, bytes) else content.stat().st_size, hashlib.sha256()
                put(b'\x02' + text(name) + struct.pack('>iqq', 0o600, 0, size))
                with io.BytesIO(content) if isinstance(content, bytes) else content.open('rb') as data:
                    while block := data.read(1 << 20):
                        checksum.update(block)
                        put(block)
                put(checksum.digest())
                total += size
            put(b'\0')
        archive.writestr('lsb-complete-session-v1/complete.bin', struct.pack('>iiqq', 0x4c534253, 1, len(files), total) + hashlib.sha256(header).digest() + digest.digest())


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'client':
        client(sys.argv[2])
    elif len(sys.argv) in (5, 6) and sys.argv[1] == 'backup':
        backup(*sys.argv[2:])
    else:
        sys.exit(__doc__)
