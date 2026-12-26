#!/usr/bin/env python3
"""Sign a tested CI APK with the original key, or refuse and leave everything as it is.

  python3 scripts/sign-apk.py --apk CI.apk --keystore KEY.jks --output LSB-Android-0.10.0.apk

Android installs an update only over the same certificate. This checks the key's own
certificate before signing anything, signs the already tested package without
rebuilding it, and then proves signature, version, alignment and an unchanged payload.
The tools come from --build-tools (Android SDK) or from the PATH (Debian and Ubuntu:
apksigner, zipalign, aapt). Set LSB_KEYSTORE_PASSWORD if it is not the documented one.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

# The certificate of every LSB Android release, as in docs/validation.md.
ORIGINAL = 'f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e'
PACKAGE = 'io.github.russianranger.lsb'
PREVIOUS_CODE = 94


def run(*command, **options):
    result = subprocess.run([str(part) for part in command], capture_output=True, **options)
    if result.returncode:
        # Never repeat the command: it may hold the password.
        raise SystemExit(Path(str(command[0])).name + ' failed: ' + (result.stderr or result.stdout).decode(errors='replace').strip()[-2000:])
    return result.stdout


def payload(apk):
    with zipfile.ZipFile(apk) as package:
        names = package.namelist()
        if package.testzip() is not None or len(names) != len(set(names)):
            raise SystemExit('The package is damaged or lists a file twice: ' + str(apk))
        return {name: hashlib.sha256(package.read(name)).hexdigest() for name in names if not name.startswith('META-INF/')}


def certificate(keystore, alias, password):
    """The key's own certificate, before it is used for anything."""
    if not keystore.is_file():
        raise SystemExit('There is no keystore at ' + str(keystore) + '. Nothing was created and nothing was signed.')
    exported = run('keytool', '-exportcert', '-keystore', keystore, '-alias', alias, '-storepass:env', 'LSB_SIGNING_PASSWORD', env=dict(os.environ, LSB_SIGNING_PASSWORD=password))
    return hashlib.sha256(exported).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apk', type=Path, required=True)
    parser.add_argument('--keystore', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--alias', default='lsb-preview')
    parser.add_argument('--build-tools', type=Path)
    options = parser.parse_args()
    password = os.environ.get('LSB_KEYSTORE_PASSWORD', 'android')

    found = certificate(options.keystore, options.alias, password)
    if found != ORIGINAL:
        raise SystemExit('This is not the original key. Its certificate is ' + found + ', and an update needs ' + ORIGINAL + '. Nothing was signed.')
    if options.output.exists() or options.output.resolve() == options.apk.resolve():
        raise SystemExit('Choose a new output file: ' + str(options.output))

    if options.build_tools:
        signer = ['java', '-jar', options.build_tools / 'lib/apksigner.jar']
        align, inspect = options.build_tools / 'zipalign', options.build_tools / 'aapt2'
    else:
        tools = {name: shutil.which(name) for name in ('apksigner', 'zipalign', 'aapt2')}
        if not all(tools.values()):
            raise SystemExit('Missing tools: ' + ', '.join(name for name, path in tools.items() if not path) + '. Give --build-tools or install them.')
        signer, align, inspect = [tools['apksigner']], tools['zipalign'], tools['aapt2']

    before = payload(options.apk)
    environment = dict(os.environ, LSB_SIGNING_PASSWORD=password)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.signing-', dir=options.output.parent) as work:
        signed = Path(work) / 'signed.apk'
        run(*signer, 'sign', '--ks', options.keystore, '--ks-key-alias', options.alias, '--ks-pass', 'env:LSB_SIGNING_PASSWORD', '--key-pass', 'env:LSB_SIGNING_PASSWORD',
            '--out', signed, options.apk, env=environment)
        report = run(*signer, 'verify', '--verbose', '--print-certs', signed).decode()
        signers = re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$', report, re.M)
        if signers != [ORIGINAL] or not re.search(r'v2\): true', report) or not re.search(r'v3\): true', report):
            raise SystemExit('The signed package did not verify:\n' + report)
        run(align, '-c', '4', signed)
        if payload(signed) != before:
            raise SystemExit('Signing changed the contents')
        badging = run(inspect, 'dump', 'badging', signed).decode()
        package = re.match(r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging)
        if not package or package[1] != PACKAGE or int(package[2]) <= PREVIOUS_CODE:
            raise SystemExit('This package does not update the installed app: ' + badging.splitlines()[0])
        digest = hashlib.sha256(signed.read_bytes()).hexdigest()
        signed.rename(options.output)
    options.output.with_suffix('.apk.sha256').write_text(digest + '  ' + options.output.name + '\n')
    print(f'{options.output.name}: {package[1]} {package[3]} ({package[2]}), {options.output.stat().st_size} bytes, {len(before)} unchanged files, original signature')
    print('SHA-256 ' + digest)


if __name__ == '__main__':
    sys.exit(main())
