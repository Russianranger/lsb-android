#!/usr/bin/env python3
"""Put the Steam Deck package together: the launcher archive, the shared parts and the list that the installer reads.

    assemble.py --world <folder> --runtime <folder> --out <folder> [--build <number>] [--wine <archive>]

Run scripts/build-launcher.py first; it compiles the small Windows helpers. No game files are read or included.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
WINE = dict(name='wine-11.0', file='wine-11.0-amd64-wow64.tar.xz', unpacked=700,
            url='https://github.com/Kron4ek/Wine-Builds/releases/download/11.0/wine-11.0-amd64-wow64.tar.xz',
            sha256='39574efa1132c3ca0d5c77dd2eddbe4a49cca0d6cc2c290ff4924493a1c40314')
# The two versions that the app offers, from the same releases.
DXVK = {'2.5.3': 'd8e6ef7d1168095165e1f8a98c7d5a4485b080467bb573d2a9ef3e3d79ea1eb8',
        '2.7.1': 'd85ce7c79f57ecd765aaa1b9e7007cb875e6fde9f6d331df799bce73d513ce87'}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch(url, sha256, cache):
    target = cache / url.rsplit('/', 1)[1]
    if not target.exists() or digest(target) != sha256:
        cache.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix('.part')
        with urllib.request.urlopen(url, timeout=120) as answer, part.open('wb') as output:
            shutil.copyfileobj(answer, output, 1 << 20)
        if digest(part) != sha256:
            raise SystemExit('Checksum mismatch: ' + url)
        part.replace(target)
    return target


def launcher_tree(top, version, shared, cache):
    """Everything of ours. Small, and the only part that most updates replace."""
    ignore = shutil.ignore_patterns('__pycache__', '*.py[co]', '.*', '*~', 'package', '*.md')
    shutil.copytree(ROOT / 'deck', top / 'deck', ignore=ignore)
    shutil.copytree(ROOT / 'server', top / 'server', ignore=ignore)
    shutil.copytree(ROOT / 'runtime', top / 'runtime', ignore=ignore)
    probes = ROOT / 'out/runtime-probes'
    if not (probes / 'client-launch.exe').is_file():
        raise SystemExit('Run scripts/build-launcher.py first')
    shutil.copytree(probes, top / 'probe')
    files = {}
    for number, sha256 in DXVK.items():
        url = f'https://github.com/doitsujin/dxvk/releases/download/v{number}/dxvk-{number}.tar.gz'
        with tarfile.open(fetch(url, sha256, cache)) as archive:
            for name in ('d3d8', 'd3d9'):
                data = archive.extractfile(f'dxvk-{number}/x32/{name}.dll').read()
                target = 'dxvk-' + ('' if number == '2.5.3' else number + '-') + name + '.dll'
                (top / 'runtime' / target).write_bytes(data)
                files[target] = hashlib.sha256(data).hexdigest()
    (top / 'runtime/bundle.json').write_text(json.dumps(
        dict(format=1, candidate='wine11-native-x86_64', dxvk='2.5.3', files=files), indent=2) + '\n')
    (top / 'VERSION').write_text(version + '\n')
    (top / 'components.txt').write_text(''.join(shared))
    licences = top / 'licences'
    licences.mkdir()
    shutil.copy2(ROOT / 'deck/package/THIRD-PARTY.md', licences)


def pack(folder, target, level):
    names = sorted(p.name for p in folder.iterdir())
    tar = subprocess.Popen(['tar', '-C', str(folder), '--sort=name', '--mtime=2026-01-01 00:00Z', '--owner=0', '--group=0', '--numeric-owner', '-cf', '-', *names], stdout=subprocess.PIPE)
    subprocess.run(['zstd', '-q', '-T0', f'-{level}', '-f', '-o', str(target)], stdin=tar.stdout, check=True)
    if tar.wait():
        raise SystemExit('tar failed')


def main():
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--world', type=Path, required=True)
    cli.add_argument('--runtime', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    cli.add_argument('--build', default='dev')
    cli.add_argument('--wine', type=Path)
    cli.add_argument('--level', type=int, default=19)
    options = cli.parse_args()
    cache = ROOT / '.tools/deck'
    number = re.search(r"versionName '([0-9.]+)'", (ROOT / 'app/build.gradle').read_text())[1]
    version = f'{number}-deck.{options.build}'
    out = options.out
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    def shared(kind, source, unpacked, name=None, suffix='.tar.zst'):
        sha256 = digest(source)
        identity = f'{name or kind}-{sha256[:12]}'
        shutil.copyfile(source, out / (identity + suffix))
        return f'{kind} {identity} {sha256} {source.stat().st_size} {unpacked} {identity}{suffix}\n'

    wine = options.wine or fetch(WINE['url'], WINE['sha256'], cache)
    if digest(wine) != WINE['sha256']:
        raise SystemExit('Unexpected Wine archive')
    parts = [shared('runtime', options.runtime / 'runtime.tar.zst', int((options.runtime / 'runtime.mb').read_text())),
             shared('wine', wine, WINE['unpacked'], WINE['name'], '.tar.xz'),
             shared('world', options.world / 'world.tar.zst', 280)]
    with tempfile.TemporaryDirectory() as temporary:
        top = Path(temporary) / 'app'
        top.mkdir()
        launcher_tree(top, version, parts, cache)
        archive = out / f'lsb-{version}.tar.zst'
        pack(Path(temporary), archive, options.level)
        size = sum(p.stat().st_size for p in top.rglob('*') if p.is_file()) >> 20
    parts.append(f'app {version} {digest(archive)} {archive.stat().st_size} {size + 5} {archive.name}\n')
    (out / 'components.txt').write_text('lsb-deck 1\n' + ''.join(parts))
    shutil.copy2(ROOT / 'deck/install.sh', out)
    shutil.copy2(ROOT / 'deck/package/Install LSB.desktop', out)
    for path in sorted(out.iterdir()):
        print(f'{path.stat().st_size / 1e6:9.1f} MB  {path.name}')


if __name__ == '__main__':
    main()
