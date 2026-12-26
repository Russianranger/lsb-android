#!/usr/bin/env python3
"""Run the actual Android display Activity and controller on an API 33 JVM sandbox.

Test dependencies stay out of the app. No game files or native runtime are needed.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import zipfile

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--android-jar', type=Path, required=True)
p.add_argument('--maven', default=shutil.which('mvn') or str(root/'.tools/maven/apache-maven-3.9.9/bin/mvn'))
p.add_argument('--maven-settings', type=Path)
args = p.parse_args()
work = root/'out/android-tests'
deps = work/'dependencies'
classes = work/'classes'
if deps.exists(): shutil.rmtree(deps)
deps.mkdir(parents=True)
if classes.exists(): shutil.rmtree(classes)
classes.mkdir()

def run(*cmd):
    subprocess.run([str(x) for x in cmd], cwd=root, check=True)

mirrors = ('https://repo.maven.apache.org/maven2', 'https://maven-central.storage-download.googleapis.com/maven2')

def resolve(settings):
    # Maven waits half an hour for a server that does not answer, unless told otherwise.
    command = [args.maven, '-B', '-q', '-U', '-Daether.connector.connectTimeout=15000', '-Daether.connector.requestTimeout=30000',
               *(['--settings', str(settings)] if settings else []), '-f', str(root/'tests/android/pom.xml'),
               'org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies',
               '-DincludeScope=test', '-DoutputDirectory='+str(deps)]
    process = subprocess.Popen(command, cwd=root, start_new_session=True)
    try:
        return process.wait(timeout=150) == 0
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)  # the launcher script and its Java process
        process.wait()
        return False

# Not named google: that is the repository for androidx in the project file, and one name stands for one server.
google = work/'central-mirror.xml'
google.write_text('<settings><mirrors><mirror><id>central-mirror</id><mirrorOf>central</mirrorOf><url>'+mirrors[1]+'</url></mirror></mirrors></settings>\n')
for attempt in range(4):
    if resolve(args.maven_settings or (google if attempt % 2 else None)): break
    print(f'Downloading the test dependencies failed (attempt {attempt+1} of 4).', flush=True)
else:
    raise SystemExit('Could not download the test dependencies from Maven Central or its Google mirror.')
for aar in deps.glob('*.aar'):
    with zipfile.ZipFile(aar) as z:
        aar.with_suffix('.jar').write_bytes(z.read('classes.jar'))
# Robolectric 4.14.1 uses the API 33 runtime and the API 35 resources SDK.
# Resolve these large artifacts once before JUnit. Its dynamic resolver retries
# a failed Maven Central download for every test in the suite.
sandbox = work/'sandbox'
sandbox.mkdir(exist_ok=True)
sdk_jars = {
    '13-robolectric-9030017-i7': '1c3fd182c03d47626686ca3b39c4ec5bdb0898b1056f4eb8f96f32c6209a5c04',
    '15-robolectric-12650502-i7': '33c2d7cc4186d4605269d5d411fa1818972c5b30a9f70bfbbd3d430b076af52f',
}

def valid_jar(path, digest):
    if not path.is_file(): return False
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == digest

for version, digest in sdk_jars.items():
    name = f'android-all-instrumented-{version}.jar'
    target = sandbox/name
    if valid_jar(target, digest): continue
    artifact = f'org/robolectric/android-all-instrumented/{version}/{name}'
    with tempfile.TemporaryDirectory(dir=sandbox) as staging:
        partial = Path(staging)/name
        for mirror in mirrors:
            print(f'Downloading {name} from {mirror}', flush=True)
            result = subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                                     '--connect-timeout', '15', '--max-time', '180', '--output', str(partial), f'{mirror}/{artifact}'])
            if result.returncode == 0 and valid_jar(partial, digest):
                partial.replace(target)
                break
        else:
            raise SystemExit(f'Could not download and verify {name} from Maven Central or its Google mirror.')

classpath = os.pathsep.join(map(str, [classes, args.android_jar.resolve(), *sorted(deps.glob('*.jar'))]))
sources = sorted((root/'app/src/main/java').rglob('*.java')) + sorted((root/'tests/android').glob('*.java'))
run('java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-cp', classpath, '-d', classes, *sources)
run('java', '--add-opens=java.base/java.io=ALL-UNNAMED', '-ea', '-Drobolectric.offline=true', '-Drobolectric.dependency.dir='+str(sandbox),
    '-cp', classpath, 'org.junit.runner.JUnitCore',
    *('io.github.russianranger.lsb.'+test.stem for test in sorted((root/'tests/android').glob('*Test.java'))))
