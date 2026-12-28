"""Persistent, private CMake inputs and outputs for the managed source builder."""
import contextlib
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import sys


@contextlib.contextmanager
def workspace_lock(workspace):
    workspace.mkdir(parents=True, exist_ok=True)
    fd = os.open(workspace, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another server build is already running") from error
        yield
    finally:
        os.close(fd)


def recover(workspace):
    published = workspace / "server"
    previous = workspace / "previous"
    if previous.exists():
        if published.exists():
            shutil.rmtree(previous)
        else:
            previous.rename(published)
    pending = workspace / "pending"
    if pending.exists():
        shutil.rmtree(pending)


def publish(workspace):
    published = workspace / "server"
    previous = workspace / "previous"
    if published.exists():
        published.rename(previous)
    try:
        (workspace / "pending").rename(published)
    except BaseException:
        if previous.exists():
            previous.rename(published)
        raise
    if previous.exists():
        shutil.rmtree(previous)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def configuration(root, options, hook):
    # Debian's package database also catches upgrades to GCC's internal cc1plus,
    # system headers, linker and static libraries at the same absolute paths.
    env_names = ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS', 'CPATH', 'LIBRARY_PATH',
                 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'CMAKE_GENERATOR', 'CMAKE_PREFIX_PATH',
                 'CMAKE_TOOLCHAIN_FILE', 'PKG_CONFIG_PATH', 'CMAKE_LIBRARY_PATH', 'CMAKE_INCLUDE_PATH',
                 'CMAKE_GENERATOR_PLATFORM', 'CMAKE_GENERATOR_TOOLSET', 'CMAKE_GENERATOR_INSTANCE')
    tools = {}
    for name in ('gcc-15', 'g++-15', 'cmake', 'ld', 'as', 'make', 'ninja'):
        path = shutil.which(name)
        if path:
            tools[name] = [path, digest(Path(path))]
    packages = Path('/var/lib/dpkg/status')
    toolchain_file = os.environ.get('CMAKE_TOOLCHAIN_FILE')
    return dict(format=1, root=str(root), architecture=os.uname().machine,
                python=sys.version, options=options, hook=digest(hook), tools=tools,
                packages=digest(packages) if packages.is_file() else None,
                toolchain=digest(Path(toolchain_file)) if toolchain_file and Path(toolchain_file).is_file() else None,
                environment={name: os.environ.get(name) for name in env_names})


def same_file(left, right):
    a, b = left.stat(), right.stat()
    if a.st_size != b.st_size or stat.S_IMODE(a.st_mode) != stat.S_IMODE(b.st_mode):
        return False
    with left.open('rb') as x, right.open('rb') as y:
        while True:
            block = x.read(131072)
            if block != y.read(131072):
                return False
            if not block:
                return True


def is_generated_enum(path):
    return path.parent == Path('scripts/enum') and path.name.endswith('.codegen.lua')


def enum_input(path):
    parts = path.parts
    return (parts[:2] == ('tools', 'codegen') or
            (path.suffix == '.yaml' and (parts[0] == 'data' and parts[:2] != ('data', 'zones') or
                                          len(parts) == 4 and parts[0] == 'modules' and parts[2] == 'data')))


def mirror(source, target, programs, cancelled, publishing=False):
    """Mirror regular source by contents. Generated caches never cross this boundary."""
    excluded = {'.git', '.venv', 'venv', 'build', 'logs', 'log', 'mysql', 'node_modules', '__pycache__'}
    changed, removed = [], []

    def delete(path, relative):
        if path.is_symlink() or not path.is_dir():
            path.unlink()
            removed.append(relative)
        else:
            for child in path.iterdir():
                cancelled()
                delete(child, relative / child.name)
            path.rmdir()

    def visit(relative):
        left, right = source / relative, target / relative
        for name in sorted(set(os.listdir(left)) | set(os.listdir(right))):
            cancelled()
            if name == '__pycache__' and publishing and (right / name).exists():
                delete(right / name, relative / name)
            if name in excluded or relative == Path('.') and name in {'.cpm-cache', 'android-build.json', *programs}:
                continue
            path = relative / name
            src, dst = source / path, target / path
            if src.is_symlink():
                raise ValueError('Build payload contains a symlink: ' + str(path))
            if not src.exists():
                if publishing or not is_generated_enum(path):
                    delete(dst, path)
                continue
            if src.is_dir():
                if dst.is_symlink() or dst.exists() and not dst.is_dir():
                    delete(dst, path)
                dst.mkdir(exist_ok=True)
                visit(path)
            elif src.is_file():
                if dst.is_symlink() or dst.is_dir():
                    delete(dst, path)
                if not dst.exists() or not same_file(src, dst):
                    # Never import ZIP/git mtimes. Make and Ninja must see a newly
                    # changed input even if an archive backdates it to 1980.
                    shutil.copy(src, dst)
                    changed.append(path)
            else:
                raise ValueError('Unsupported build input: ' + str(path))
    visit(Path('.'))
    return changed, removed


def prepare_python(root, requirements, command, atomic):
    venv = root / '.venv'
    receipt = root.parent / 'python-requirements.json'
    # Includes, editable installs and URLs can bring their own mutable inputs.
    # Re-resolve such requirements each run. Straight package constraints can
    # reuse the exact installed venv, including offline on the handheld.
    value = digest(requirements) if requirements.is_file() else ''
    simple = not value or all(
        re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.!~<>=,*+\-]*', line.split('#', 1)[0].strip())
        for line in requirements.read_text().splitlines() if line.split('#', 1)[0].strip())
    if (venv / 'bin/python').is_file() and receipt.is_file() and simple:
        if json.loads(receipt.read_text()) == value:
            return
    if venv.exists():
        shutil.rmtree(venv)
    receipt.unlink(missing_ok=True)
    command(['/usr/bin/python3', '-m', 'venv', str(venv)], timeout=120)
    if requirements.is_file():
        command([venv / 'bin/pip', 'install', '-r', requirements], cwd=root, timeout=1800)
    atomic(receipt, value)


def workspace_mode(directory, key):
    if directory.is_symlink():
        raise ValueError('Invalid incremental build directory')
    if not directory.exists():
        return 'first'
    root = directory / 'server'
    try:
        saved = json.loads((directory / 'configuration.json').read_text())
    except (FileNotFoundError, ValueError):
        return 'clean'
    if saved == key and root.is_dir() and not root.is_symlink() and not (directory / 'interrupted').exists():
        return 'incremental'
    return 'clean'


def prepare(directory, candidate, options, hook, programs, clean, cancelled, command, atomic):
    root = directory / 'server'
    key = configuration(root, options, hook)
    saved = directory / 'configuration.json'
    mode = workspace_mode(directory, key)
    if mode != 'first' and (clean or mode == 'clean'):
        shutil.rmtree(directory)
        mode = 'clean'
    root.mkdir(parents=True, exist_ok=True)
    # Left behind only by an ungraceful exit. Do not trust partially written
    # objects, linked targets or generated files from a killed build process.
    (directory / 'interrupted').touch()
    if mode != 'incremental':
        # Upstream embeds git describe in a common object. A fresh snapshot Git
        # date or dirty bit for every Lua edit would relink every server role.
        command(['git', 'init', '-q'], cwd=root)
        command(['git', '-c', 'user.name=LSB Android', '-c', 'user.email=local@localhost',
                 'commit', '--allow-empty', '-qm', 'Managed server build'], cwd=root)
        atomic(saved, key)
    changed, removed = mirror(candidate, root, programs, cancelled)
    edits = changed + removed
    if mode == 'incremental' and any(path.name == 'CMakeLists.txt' or path.suffix == '.cmake'
                                     or path == Path('modules/init.txt') for path in edits):
        # Re-read upstream option defaults (including newly registered modules).
        # Dropping this settings file retains the generated object directories.
        (root / 'build/CMakeCache.txt').unlink(missing_ok=True)
    # Track input-supplied generated Lua separately. An exported build can
    # carry these files; if a later import removes one, regenerate its definition
    # or retire it even when the native generator's stamp would skip the run.
    enum_inputs = directory / 'enum-lua-inputs.json'
    supplied = sorted(path.name for path in (candidate / 'scripts/enum').glob('*.codegen.lua'))
    previous = json.loads(enum_inputs.read_text()) if enum_inputs.is_file() else []
    atomic(enum_inputs, supplied)
    enum_stamp = root / 'build/generated/.enum_codegen.stamp'
    old_headers = {}
    recheck_enums = previous != supplied or any(enum_input(path) or is_generated_enum(path) or
                    path in (Path('CMakeLists.txt'), Path('cmake/Codegen.cmake')) for path in edits)
    if mode == 'incremental' and recheck_enums:
        # The upstream enum generator skips deleted inputs and does not prune
        # renamed headers or Lua tables. Reconcile a fresh set at configure time.
        enum_stamp.unlink(missing_ok=True)
        for path in (root / 'build/generated/data/enums').glob('*.h'):
            old_headers[path] = (digest(path), path.stat().st_mtime_ns)
            path.unlink()
        for path in (root / 'scripts/enum').glob('*.codegen.lua'):
            if not (candidate / path.relative_to(root)).exists():
                path.unlink()
    query = root / 'build/.cmake/api/v1/query/codemodel-v2'
    query.parent.mkdir(parents=True, exist_ok=True)
    if not query.exists():
        query.touch()
    return dict(mode=mode, changed_files=len(changed), removed_files=len(removed)), old_headers


def preserve_header_times(headers):
    for path, (previous, mtime) in headers.items():
        if path.is_file() and digest(path) == previous:
            os.utime(path, ns=(path.stat().st_atime_ns, mtime))


def target_paths(root):
    """Ask the current CMake graph which file it actually linked for each target."""
    build = root / 'build'
    reply = build / '.cmake/api/v1/reply'
    indices = sorted(reply.glob('index-*.json'))
    if not indices:
        if (build / 'CMakeCache.txt').is_file():
            raise RuntimeError('CMake did not report the server target outputs')
        return None  # Isolated fixture builds without a CMake cache.
    index = json.loads(indices[-1].read_text())
    model = json.loads((reply / index['reply']['codemodel-v2']['jsonFile']).read_text())
    config = next(item for item in model['configurations'] if item['name'] in ('Release', ''))
    paths = {}
    for entry in config['targets']:
        if not entry['name'].startswith('xi_'):
            continue
        target = json.loads((reply / entry['jsonFile']).read_text())
        if target['type'] == 'EXECUTABLE':
            artifacts = target['artifacts']
            if len(artifacts) == 1:
                output = (build / artifacts[0]['path']).resolve()
                if not output.is_relative_to(root.resolve()):
                    raise ValueError('Server target output is outside its private workspace')
                paths[entry['name']] = output
    return paths


def executable_stamps(outputs, programs):
    """Measure CMake's linker outputs before they are copied into the deployment."""
    stamps = {}
    for name in programs:
        path = outputs.get(name)
        if path is not None:
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            stamps[name] = (path, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return stamps
