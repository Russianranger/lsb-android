"""Isolated, generation-based LSB deployment. Never touches Termux or client files."""
import fcntl
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid

# The supervisor is also launched via runpy and loaded from its file by build tools.
# Resolve sibling server packages exactly as a direct manager.py invocation would.
SERVER_TOOLS = str(Path(__file__).resolve().parent)
if SERVER_TOOLS not in sys.path:
    sys.path.insert(0, SERVER_TOOLS)

STATE=Path('/state')
RUN=Path('/server-run')
LOGS=Path('/server-logs')
INPUT=Path('/input')
PROCESSES=('xi_world','xi_search','xi_map','xi_connect')
ALL_PROCESSES=PROCESSES+('xi_profile',)
DB_PORT=13306
# The host decides which ELF machine a managed build must have.
ELF_MACHINE={'aarch64':183,'x86_64':62}[os.uname().machine]
ARCH_LABEL={'aarch64':'ARM64','x86_64':'x86-64'}[os.uname().machine]
STARTUP_TIMEOUT_SECONDS=30*60
PAYLOAD_FINGERPRINT_VERSION=2
# The map saves characters and zone state on SIGTERM. MariaDB then flushes its
# pages. Both can be slow on warm flash storage, so neither is killed early.
WORKER_STOP_SECONDS=60
DATABASE_STOP_SECONDS=600
DATABASE_RECOVERY_SECONDS=600
children=[]
secret_values=[]
# The one MariaDB process this supervisor started, and the generation it serves.
database=None

def atomic(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.new')
    with temp.open('w') as f:json.dump(value,f,indent=2);f.flush();os.fsync(f.fileno())
    temp.replace(path)

def status(phase, message, **fields):
    atomic(RUN/'status.json',dict(phase=phase,message=message,**fields))

def cancelled():
    if (RUN/'stop').exists():raise InterruptedError('Server operation stopped')

def checked_name(name):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',name or ''):raise ValueError('Use a database name with letters, digits and underscores')
    if name.lower() in ('mysql','sys','information_schema','performance_schema'):raise ValueError('Choose a game database name')
    return name

def source_root(root):
    candidates=[]
    def walk(p, depth):
        if (p/'CMakeLists.txt').is_file() and (p/'src').is_dir() and (p/'sql').is_dir():candidates.append(p);return
        if depth:
            for child in p.iterdir():
                if child.is_dir() and not child.is_symlink() and child.name not in ('.git','build','ext'):walk(child,depth-1)
    walk(root,8)
    if len(candidates)!=1:raise ValueError('Import exactly one server folder with CMakeLists.txt, src/ and sql/')
    return candidates[0]

def source_info(root):
    files={}
    for name in ('CMakeLists.txt','settings/default/login.lua','settings/login.lua'):
        path=root/name
        if path.is_file():files[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    version='unknown'
    for name in ('settings/default/login.lua','settings/login.lua'):
        path=root/name
        if path.is_file():
            match=re.search(r"^\s*CLIENT_VER\s*=\s*['\"]([^'\"]+)['\"]",path.read_text(errors='replace'),re.M)
            if match:version=match[1]
    return dict(expected_client=version,source_hashes=files,meshes={name:(root/name).is_dir() and any((root/name).iterdir()) for name in ('navmeshes','ximeshes')})

def required_programs(root):
    """Older imported revisions have four services; newer sources require profiles."""
    profile=root/'src/profile/CMakeLists.txt'
    declared=False
    if profile.is_file():
        text=re.sub(r'#[^\n]*','',profile.read_text(errors='replace'))
        declared=bool(re.search(r'\b(?:xi_add_executable|add_executable)\s*\(\s*xi_profile\b',text,re.I))
    return ALL_PROCESSES if declared or (root/'xi_profile').exists() else PROCESSES


def prepare_meshes(root, identity, download=True, receipt=None):
    # GitHub source archives omit submodules. Runtime data is installed only in
    # a generation, after checking its compiled payload; never change the
    # reusable build or infer its identity from a newly fetched source.
    if not (root/'.gitmodules').is_file():return {}
    spec=importlib.util.spec_from_file_location('lsb_runtime_meshes',Path(__file__).with_name('meshes.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if not download:return module.validate(root)
    def progress(message):
        print(message,flush=True);status('preparing_meshes',message)
    if receipt:
        # A deleted generation must not leave its record behind.
        for other in receipt.parent.glob('*.json*'):
            if not (STATE/'generations'/other.name.split('.')[0]).is_dir():other.unlink(missing_ok=True)
        return module.ensure(root,identity,progress=progress,cancelled=cancelled,cache=STATE/'mesh-cache',receipt=receipt)
    return module.ensure(root,identity,progress=progress,cancelled=cancelled,cache=STATE/'mesh-cache')

class ServerCommandError(RuntimeError):
    """The command exited on its own with an error, with no writer left running."""


def command(args, cwd=None, stdin=None, stdout=None, timeout=3600, env=None):
    cancelled()
    with (LOGS/'operation.log').open('ab') as log:
        p=subprocess.Popen([str(x) for x in args],cwd=cwd,stdin=stdin or subprocess.DEVNULL,stdout=stdout or log,stderr=log,env=env,start_new_session=True)
        children.append(p);deadline=time.monotonic()+timeout
        while p.poll() is None:
            cancelled()
            if time.monotonic()>deadline:raise RuntimeError('Server command timed out: '+str(args[0]))
            time.sleep(.15)
        if p.returncode:raise ServerCommandError('Server command failed: '+str(args[0])+' (exit '+str(p.returncode)+'). See Server operation log.')

class OwnedDatabase:
    """Evidence that one exact MariaDB process is open on one data directory.

    The marker survives a killed launcher or lost power. The next start then
    allows InnoDB time to recover, and reports it, before anything reads the data.
    """
    def __init__(self,process,generation):
        self.process=process;self.generation=generation;self.ready=False;self.marker=generation/'database-open.json'
        atomic(self.marker,dict(format=1,opened_at=time.time()))

def stop_commands():
    """Reap helper commands and game processes. The database is closed separately."""
    owned=database.process if database is not None else None
    others=[p for p in children if p is not owned]
    for p in reversed(others):
        if p.poll() is None:
            try:os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError:pass
    for p in others:
        try:p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=5)
    children[:]=[p for p in children if p is owned]

def stop_children():
    """Close every process of a finished or failed operation, database last."""
    stop_commands()
    if database is not None:close_database()
    children.clear()

def close_database(creds=None):
    """Ask our MariaDB to shut down and wait until that process has exited.

    mariadb-admin returning, a closed socket or a removed PID file is not proof
    that the last pages reached storage. Only the process exit is. Nothing copies
    or reopens the data before then.
    """
    global database
    owned=database
    if owned is None:return
    process=owned.process;started=time.monotonic();told=0
    if process.poll() is None:
        requested=False
        if creds is not None:
            try:requested=subprocess.run(['mariadb-admin',cnf('root',creds['root']),'shutdown'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30).returncode==0
            except subprocess.TimeoutExpired:requested=True # Accepted: the client was still waiting for the flush.
            except OSError:pass # A full disk can refuse the client options file.
        if not requested and process.poll() is None:
            # MariaDB runs the same orderly shutdown for SIGTERM.
            try:os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError:pass
    while process.poll() is None:
        waited=time.monotonic()-started
        if waited>DATABASE_STOP_SECONDS:break
        if waited-told>=2:
            told=waited
            try:status('closing_database','The database is saving its last changes ('+str(int(waited))+'s). Keep LSB open until this finishes.',waited_seconds=int(waited))
            except OSError:pass
        time.sleep(.1)
    if process.poll() is None:
        # Bounded failure. InnoDB replays its log, and the marker stays behind.
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        try:process.wait(timeout=30)
        except subprocess.TimeoutExpired:raise RuntimeError('The database could not be stopped. Restart the device before using this world again.') from None
        code=None
    else:code=process.returncode
    database=None
    children[:]=[p for p in children if p is not process]
    # A start that the player cancelled before the first connection has nothing
    # to lose. Keep its marker, so the next start still allows for recovery.
    if code!=0 and not owned.ready:return
    if code!=0:
        raise RuntimeError('The database did not close normally'+(' within '+str(DATABASE_STOP_SECONDS//60)+' minutes' if code is None else '')+'. Its saved log will be replayed on the next start. Start this world once before copying or restoring it.')
    owned.marker.unlink(missing_ok=True)

def generated_build_path(root,path):
    # Upstream CPMCache.cmake downloads dependencies here. Asio's checkout has
    # internal compatibility symlinks (asio/include -> ../include), but none of
    # this compiler input belongs in the deployed runtime. Match only this root
    # entry: a similarly named runtime directory or an alias is still checked.
    return path.parent==root and path.name=='.cpm-cache'

def validate_snapshot_links(source,excluded):
    root=source.resolve()
    def walk(folder,ancestors):
        cancelled();resolved=folder.resolve()
        if resolved in ancestors:raise ValueError('Source contains a recursive directory link: '+folder.relative_to(source).as_posix())
        ancestors=ancestors|{resolved}
        for child in folder.iterdir():
            # Match copytree's ignore rule before inspecting or following links.
            if child.name in excluded or generated_build_path(source,child):continue
            cancelled()
            if child.is_symlink() and not child.resolve().is_relative_to(root):raise ValueError('Source contains an external symlink: '+child.relative_to(source).as_posix())
            if child.is_dir():walk(child,ancestors)
    walk(source,set())

def snapshot_source(source, target, recover_build_binaries=True):
    # ZIP imports have already rejected links. Copy only internal links from a
    # managed update; never import .git hooks, old build trees or database files.
    excluded={'.git','.venv','venv','build','logs','log','mysql','node_modules'}
    def ignore(path,names):return {name for name in names if name in excluded or generated_build_path(source,Path(path)/name)}
    validate_snapshot_links(source,excluded)
    shutil.copytree(source,target,ignore=ignore,symlinks=False)
    # Existing Linux server exports may keep their executables under build/.
    # That tree is deliberately not carried into a new build, but its one
    # unambiguous executable per process can be used for a prebuilt deployment.
    if recover_build_binaries:
        for name in required_programs(source):
            if not (target/name).exists():
                found=[p for p in (source/'build').rglob(name) if p.is_file()]
                if len(found)>1:raise ValueError('Multiple build outputs for '+name+'. Keep one executable or rebuild the imported source.')
                if found:
                    if not found[0].resolve().is_relative_to(source.resolve()):raise ValueError('Source contains an external symlink')
                    shutil.copy2(found[0],target/name)
    command(['git','init','-q'],cwd=target)
    command(['git','-c','user.name=LSB Android','-c','user.email=local@localhost','add','sql','tools','settings','CMakeLists.txt'],cwd=target)
    command(['git','-c','user.name=LSB Android','-c','user.email=local@localhost','commit','-qm','Imported server snapshot'],cwd=target)

def snapshot_deployment(source,target):
    # Restore the SQL against the active server revision, never a newly imported
    # source tree. Keep server assets including data/, custom scripts and meshes.
    excluded={'.git','.venv','venv','build','logs','log','node_modules'}
    def ignore(path,names):return {name for name in names if name in excluded or generated_build_path(source,Path(path)/name)}
    validate_snapshot_links(source,excluded)
    maps=tuple(str(source/name)+os.sep for name in ('navmeshes','ximeshes'))
    def copy(source,target):
        cancelled()
        if str(source).startswith(maps):
            from meshes import link
            if link(source,target):return target
        return shutil.copy2(source,target)
    shutil.copytree(source,target,ignore=ignore,copy_function=copy,symlinks=False)

def configure_tools(root):
    # Preserve a supplied schema revision, disable dbtool's client auto-update.
    import yaml
    file=root/'tools/config.yaml'
    values={}
    if file.exists():
        for item in yaml.safe_load(file.read_text()) or []:
            if isinstance(item,dict):values.update(item)
    values.update(mysql_bin='/usr/bin/',auto_backup=0,auto_update_client=False)
    file.write_text(yaml.safe_dump([{k:v} for k,v in values.items()]))

def checked_jobs(jobs):
    if type(jobs) is not int or not 1<=jobs<=16:raise ValueError('Use between 1 and 16 build workers')
    return jobs

def build_options(work, hook):
    return ['-DCMAKE_BUILD_TYPE=Release','-DCMAKE_C_COMPILER=gcc-15','-DCMAKE_CXX_COMPILER=g++-15',
             '-DPCH_ENABLE=OFF','-DENABLE_IPO=OFF','-DPython_EXECUTABLE='+str(work/'.venv/bin/python'),
             '-DCMAKE_PROJECT_TOP_LEVEL_INCLUDES='+str(hook)]


def compiler_launcher_options(executable):
    if not executable:return []
    return ['-DCMAKE_C_COMPILER_LAUNCHER='+executable,'-DCMAKE_CXX_COMPILER_LAUNCHER='+executable]


def compiler_cache(root):
    executable=shutil.which('ccache')
    if not executable:return [],None,dict(enabled=False,reason='Install the compiler cache from Build to reuse compiled objects.')
    # Compiler contents, flags and included headers remain ccache inputs. The
    # namespace also isolates our jemalloc hook and compatibility patch rules.
    digest=hashlib.sha256()
    for name in ('android-build.cmake','source-patches.json'):
        digest.update(Path(__file__).with_name(name).read_bytes())
    namespace='gcc15-jemalloc-'+digest.hexdigest()[:20]
    # A supplied directory is used by the CI fixture. Android defaults to its
    # persistent state directory, outside the disposable build workspace.
    directory=Path(os.environ.get('CCACHE_DIR',str(STATE/'compiler-cache')))
    if directory.is_symlink():raise ValueError('Compiler cache directory cannot be a symlink')
    directory.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,CCACHE_DIR=str(directory),CCACHE_MAXSIZE='2G',CCACHE_COMPILERCHECK='content',
             CCACHE_BASEDIR=str(root),CCACHE_NOHASHDIR='true',CCACHE_NAMESPACE=namespace)
    for name in ('CCACHE_SLOPPINESS','CCACHE_IGNOREOPTIONS','CCACHE_IGNOREHEADERS'):env.pop(name,None)
    return compiler_launcher_options(executable),env,dict(enabled=True,namespace=namespace,max_size='2 GiB',directory=str(directory))

def cache_stats(env):
    if env is None:return None
    try:
        result=subprocess.run(['ccache','--print-stats'],capture_output=True,text=True,timeout=15,env=env)
        if result.returncode:return None
        values={}
        for line in result.stdout.splitlines():
            parts=line.split()
            if len(parts)==2 and parts[1].isdigit():values[parts[0]]=int(parts[1])
        return values or None
    except (OSError,subprocess.TimeoutExpired):return None

def build(root, jobs, targets=None, report_path=None, solo_world=False, incremental_dir=None, clean=False):
    checked_jobs(jobs)
    # A compiled import may contain binaries from a different revision. Only
    # the selected source's targets may enter a new managed build.
    if incremental_dir is not None:
        for name in ALL_PROCESSES:(root/name).unlink(missing_ok=True)
    programs=tuple(targets) if targets is not None else required_programs(root)
    if not programs or len(set(programs))!=len(programs) or not set(programs).issubset(required_programs(root)):
        raise ValueError('Invalid selected server build targets')
    report_path=report_path or LOGS/'build-report.json'
    root=root.resolve();started=time.time()
    work=incremental_dir/'server' if incremental_dir is not None else root
    (root/'android-build.json').unlink(missing_ok=True)
    hook=Path(__file__).with_name('android-build.cmake').resolve()
    options=build_options(work,hook)
    cache_options,cache_env,cache=compiler_cache(work)
    options+=cache_options
    cache['before']=cache_stats(cache_env)
    report=dict(format=1,state='building',started_at=started,source=source_info(root),compiler_cache=cache,
                allocator='jemalloc',jobs=jobs,programs=list(programs),cmake_options=options,
                build_hook_sha256=hashlib.sha256(hook.read_bytes()).hexdigest())
    atomic(report_path,report)
    try:
        if solo_world:
            from solo_world import FORMAT, install
            install(root)
            report['solo_world'] = FORMAT
        report['patches']=apply_source_patches(root)
        headers={}
        if incremental_dir is not None:
            import incremental
            status('building','Checking the saved compiler workspace against this source…')
            report['incremental'],headers=incremental.prepare(incremental_dir,root,options,hook,
                    ALL_PROCESSES,clean,cancelled,command,atomic)
        atomic(report_path,report)
        status('building','Preparing the selected source and Python build dependencies…')
        requirements=work/'tools/requirements.txt'
        if incremental_dir is not None:
            incremental.prepare_python(work,requirements,command,atomic)
        else:
            command(['/usr/bin/python3','-m','venv',str(work/'.venv')],timeout=120)
            if requirements.is_file():command([work/'.venv/bin/pip','install','-r',requirements],cwd=work,timeout=1800)
        if incremental_dir is None:
            for name in programs:(root/name).unlink(missing_ok=True)
        env=dict(cache_env or os.environ,PYTHONDONTWRITEBYTECODE='1')
        status('building','Configuring the server with jemalloc…')
        command(['cmake','-S',work,'-B',work/'build',*options],cwd=work,env=env)
        if headers:incremental.preserve_header_times(headers)
        before=None
        if incremental_dir is not None:
            configured_outputs=incremental.target_paths(work)
            if configured_outputs is not None:
                before=incremental.executable_stamps(configured_outputs,programs)
        message=('Checking dependencies and building changed server files' if report.get('incremental',{}).get('mode')=='incremental'
                 else 'Compiling '+', '.join(programs)+' with jemalloc')
        status('building',message+'…')
        try:
            command(['cmake','--build',work/'build','--parallel',str(jobs),'--target',*programs],cwd=work,timeout=max(7200,21600//jobs),env=env)
        except ServerCommandError:
            # Make/Ninja completed and cleaned their failed target. Their
            # completed objects are useful when the source error is corrected.
            if incremental_dir is not None:(incremental_dir/'interrupted').unlink(missing_ok=True)
            raise
        outputs=None
        if incremental_dir is not None:
            outputs=incremental.target_paths(work)
            if before is not None and outputs is not None:
                after=incremental.executable_stamps(outputs,programs)
                report['incremental']['rebuilt_programs']=[name for name in programs if after.get(name)!=before.get(name)]
            # Include files generated into the source by upstream, particularly
            # scripts/enum/*.codegen.lua, in the independently deployable payload.
            incremental.mirror(work,root,ALL_PROCESSES,cancelled,publishing=True)
        for name in programs:
            binary=outputs.get(name) if outputs is not None else work/name
            if binary is None:
                raise RuntimeError('CMake did not report an executable target for '+name)
            if not binary.is_file():
                if outputs is not None:raise RuntimeError('Build did not produce '+name)
                found=[p for p in (work/'build').rglob(name) if p.is_file()]
                if len(found)!=1:raise RuntimeError('Build did not produce '+name)
                binary=found[0]
            if binary!=root/name:shutil.copy2(binary,root/name)
        status('building','Checking '+ARCH_LABEL+' binaries and jemalloc linkage…')
        validate_binaries(root,programs)
        report['binaries']=validate_jemalloc(root,programs)
        cache['after']=cache_stats(cache_env)
        report.update(state='passed',finished_at=time.time(),elapsed_seconds=round(time.time()-started,2))
        if incremental_dir is not None:(incremental_dir/'interrupted').unlink()
        atomic(root/'android-build.json',report)
        atomic(report_path,report)
        return report
    except Exception as error:
        report.update(state='stopped' if isinstance(error,InterruptedError) else 'failed',
                      error=str(error),finished_at=time.time(),elapsed_seconds=round(time.time()-started,2))
        atomic(report_path,report)
        raise

def apply_source_patches(root):
    """Small, recorded compatibility fixes in the disposable source copy only."""
    patches=json.loads(Path(__file__).with_name('source-patches.json').read_text())
    # Preflight every group before writing. Related changes (such as a decoded
    # write and its caller's capacity) must apply together; unrelated fixes can
    # be absent from an older source revision without blocking other groups.
    matches={}
    for patch in patches:
        path=root/patch['path'];matched=False
        if path.is_file():
            raw=path.read_bytes();text=raw.decode('utf-8')
            newline='\r\n' if b'\r\n' in raw else '\n'
            before=text.count(patch['before'].replace('\n',newline))
            after=text.count(patch['after'].replace('\n',newline))
            if before+after>1:raise ValueError('Ambiguous source patch '+patch['id']+'; selected source needs review')
            matched=before+after==1
        matches.setdefault(patch['group'],[]).append(matched)
    for group,found in matches.items():
        if any(found) and not all(found):
            raise ValueError('The '+group+' compatibility patch set does not match this source; selected source needs review')
    evidence=[]
    for patch in patches:
        cancelled();path=root/patch['path']
        item=dict(id=patch['id'],group=patch['group'],path=patch['path'],state='not_applicable')
        if path.is_file():
            original=path.read_bytes();text=original.decode('utf-8')
            # Retain the upstream line-ending convention in the staged file.
            newline='\r\n' if b'\r\n' in original else '\n'
            before=patch['before'].replace('\n',newline)
            after=patch['after'].replace('\n',newline)
            count=text.count(before);applied=text.count(after)
            if count>1 or applied>1 or (count and applied):
                raise ValueError('Ambiguous source patch '+patch['id']+'; selected source needs review')
            if count:
                updated=text.replace(before,after,1).encode('utf-8')
                path.write_bytes(updated)
                item.update(state='applied',before_sha256=hashlib.sha256(original).hexdigest(),
                            after_sha256=hashlib.sha256(updated).hexdigest())
            elif applied:
                item.update(state='already_applied',after_sha256=hashlib.sha256(original).hexdigest())
        evidence.append(item)
    return evidence

def validate_jemalloc(root, programs=None):
    """Installing a package or mentioning it in CMake is not linkage proof."""
    binaries={}
    for name in (required_programs(root) if programs is None else programs):
        cancelled();path=root/name
        result=subprocess.run(['readelf','-d',str(path)],capture_output=True,text=True,timeout=30,
                              env=dict(os.environ,LC_ALL='C'))
        if result.returncode:raise RuntimeError('Cannot inspect allocator linkage for '+name)
        needed=re.findall(r'\(NEEDED\).*?\[([^\]]+)\]',result.stdout)
        if 'libjemalloc.so.2' not in needed:
            raise RuntimeError(name+' was built without a shared jemalloc dependency; build rejected')
        # Linux resolves malloc in dependency order. Reject libc taking priority.
        if 'libc.so.6' in needed and needed.index('libc.so.6')<needed.index('libjemalloc.so.2'):
            raise RuntimeError(name+' links libc before jemalloc; build rejected')
        with path.open('rb') as stream:
            digest=hashlib.file_digest(stream,'sha256').hexdigest()
        binaries[name]=dict(sha256=digest,
                            bytes=path.stat().st_size,needed=needed,allocator='libjemalloc.so.2')
    return binaries

def tree_fingerprint(root, include_binaries=True, version=PAYLOAD_FINGERPRINT_VERSION):
    """Hash copied source/runtime payload; never generated builds or log files."""
    if type(version) is not int or version not in (1,PAYLOAD_FINGERPRINT_VERSION):raise ValueError('Unsupported build payload fingerprint version')
    excluded={'.git','.venv','venv','build','logs','log','mysql','node_modules','android-build.json'}
    digest=hashlib.sha256();count=0
    def walk(folder):
        nonlocal count
        for path in sorted(folder.iterdir(),key=lambda p:p.name):
            cancelled()
            if path.name in excluded or (not include_binaries and path.parent==root and path.name in ALL_PROCESSES):continue
            if version>=2 and generated_build_path(root,path):continue
            if path.is_symlink():raise ValueError('Build payload contains a symlink: '+path.relative_to(root).as_posix())
            relative=path.relative_to(root).as_posix().encode()
            if path.is_dir():
                digest.update(b'directory\0'+relative+b'\0');walk(path)
            elif path.is_file():
                with path.open('rb') as stream:value=hashlib.file_digest(stream,'sha256').digest()
                digest.update(b'file\0'+relative+b'\0'+value);count+=1
                if count%1000==0:print('Verified '+str(count)+' source files',flush=True)
            else:raise ValueError('Build payload contains an unsupported file: '+path.relative_to(root).as_posix())
    walk(root)
    return digest.hexdigest()

def selected_source(req, content_hash):
    # Provenance describes the selected acquisition, not a synthetic snapshot Git commit.
    identity=req.get('source_identity',{})
    if not isinstance(identity,dict):raise ValueError('Source identity must be an object')
    result={key:str(identity[key])[:1000] for key in ('repository','ref','commit','origin','snapshot_id') if key in identity}
    result['content_sha256']=content_hash
    return result

def build_source(req):
    import incremental
    source=source_root(INPUT);workspace=STATE/'source-build'
    with incremental.workspace_lock(workspace):
        incremental.recover(workspace)
        root=workspace/'pending'
        try:
            status('copying','Preparing the selected source for the incremental build…')
            snapshot_source(source,root,recover_build_binaries=False)
            identity=selected_source(req,tree_fingerprint(root,include_binaries=False))
            report=build(root,checked_jobs(req.get('jobs',2)),solo_world=req.get('solo_world') is True,
                         incremental_dir=workspace/'incremental',clean=req.get('clean_build') is True)
            identity['expected_client']=report['source']['expected_client']
            report.update(build_id=str(uuid.uuid4()),selected_source=identity,content_sha256=tree_fingerprint(root),
                          content_fingerprint_version=PAYLOAD_FINGERPRINT_VERSION)
            atomic(root/'android-build.json',report)
            cancelled();incremental.publish(workspace)
            atomic(LOGS/'build-report.json',report)
            status('build_ready','Jemalloc build '+report['build_id'][:8]+' is ready. Choose its database, then check and deploy this exact build.',build=report)
        finally:
            # No child may keep writing private objects after a cancelled build
            # releases its lock. The last published build remains independently usable.
            stop_children()
            if root.exists():shutil.rmtree(root)


def check_solo_build_revision(report):
    if report.get('solo_world') == 1:
        raise ValueError('This early solo build has a squad startup issue. In Build step 2, enable handheld solo features and rebuild the fetched source, then stage it again with your current player data.')

def load_build(build_id=None):
    workspace=STATE/'source-build'
    root=workspace/'server';path=root/'android-build.json'
    if not root.exists() and (workspace/'previous').exists():
        # A process was killed between the two publication renames.
        import incremental
        with incremental.workspace_lock(workspace):incremental.recover(workspace)
    if not path.is_file():raise ValueError('Build the selected source with jemalloc first')
    report=json.loads(path.read_text())
    check_solo_build_revision(report)
    if report.get('state')!='passed' or report.get('allocator')!='jemalloc':raise ValueError('The latest build did not pass jemalloc validation')
    if build_id is not None and (not build_id or report.get('build_id')!=build_id):raise ValueError('The selected build changed. Review the latest successful build before staging it.')
    if set(required_programs(root))-set(report.get('binaries',{})):
        raise ValueError('This older build is missing xi_profile. Use Repair missing profile service for its current deployment, or rebuild this source before staging it again.')
    validate_binaries(root);binaries=validate_jemalloc(root)
    if binaries!=report.get('binaries'):raise ValueError('Built binaries changed after compilation; rebuild the selected source')
    fingerprint_version=report.get('content_fingerprint_version',1)
    if report.get('content_sha256') and tree_fingerprint(root,version=fingerprint_version)!=report['content_sha256']:raise ValueError('Built source or runtime files changed after compilation; rebuild the selected source')
    recorded=report.get('source',{});actual=source_info(root)
    if recorded.get('expected_client')!=actual['expected_client'] or recorded.get('source_hashes')!=actual['source_hashes']:
        raise ValueError('The built source no longer matches its recorded source and client version')
    # Older complete receipts included CPM files. Validate their original scope
    # before returning the cache-free staging hash; never rebaseline an altered
    # receipt. The persisted receipt remains available for its original check.
    if report.get('content_sha256') and fingerprint_version==1:
        report=dict(report,content_sha256=tree_fingerprint(root),content_fingerprint_version=PAYLOAD_FINGERPRINT_VERSION)
    return root,report

def adopt_build(req):
    # A previous app's receipt can prove binaries, but cannot prove a repository
    # identity. Never relabel these files as the currently fetched source.
    root,report=load_build()
    if not report.get('build_id'):
        report.update(build_id=str(uuid.uuid4()),
                      selected_source=dict(origin='Previously built source; original repository not recorded',expected_client=report['source']['expected_client']),
                      content_sha256=tree_fingerprint(root),content_fingerprint_version=PAYLOAD_FINGERPRINT_VERSION,adopted_at=time.time())
        atomic(root/'android-build.json',report);atomic(LOGS/'build-report.json',report)
    status('build_ready','Existing successful jemalloc build verified. Its original repository identity was not recorded.',build=report)

def initialize_database(generation,name):
    name=checked_name(name);creds=start_database(generation)
    sql("CREATE DATABASE `"+name+"` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci; CREATE USER 'lsb'@'localhost' IDENTIFIED BY '"+creds['game']+"'; CREATE USER 'lsb'@'127.0.0.1' IDENTIFIED BY '"+creds['game']+"'; GRANT ALL ON `"+name+"`.* TO 'lsb'@'localhost'; GRANT ALL ON `"+name+"`.* TO 'lsb'@'127.0.0.1';",creds['root'])
    return creds

DATABASE_TOOL_MODULES=('mariadb','git','yaml','colorama','zmq')

def prepare_python(root):
    if (root/'.venv/bin/python').exists():return
    if all(importlib.util.find_spec(name) for name in DATABASE_TOOL_MODULES):
        # This runtime already has what dbtool imports: neither pip nor a network is needed.
        command(['/usr/bin/python3','-m','venv','--system-site-packages','--without-pip',root/'.venv']);return
    command(['/usr/bin/python3','-m','venv',root/'.venv'])
    command([root/'.venv/bin/pip','install','-r',root/'tools/requirements.txt'],cwd=root,timeout=1800)

def prepare_database(root,name,creds,mode):
    prepare_python(root)
    configure_tools(root)
    config=RUN/'update-credentials.json'
    atomic(config,dict(database=name,password=creds['game'],mode=mode));os.chmod(config,0o600)
    try:command([root/'.venv/bin/python',Path(__file__).with_name('db_update.py'),root,RUN/'mysql.sock',config],cwd=root,timeout=3600)
    finally:config.unlink(missing_ok=True)

def is_solo_deployment(generation):
    meta = json.loads((generation / 'deployment.json').read_text())
    return bool((meta.get('build') or {}).get('solo_world'))


def prepare_world_database(root, enabled, name, creds):
    from solo_world import prepare_schema, retire
    def query(statement):
        return sql(statement, creds['game'], 'lsb', name)
    if enabled:
        prepare_schema(root, query)
    else:
        retire(query)


def write_staged(generation,info):
    atomic(generation/'deployment.json',info)
    atomic(STATE/'staged.json',info)

def active_generation():
    path=STATE/'active.json'
    return json.loads(path.read_text()).get('current') if path.is_file() else None

def file_sha256(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def invalidate_database_stage(reason):
    path=STATE/'staged.json'
    if not path.is_file():return
    info=json.loads(path.read_text())
    if info.get('database_mode')!='copy-current' or info.get('generation')==active_generation():return
    if info.get('staged_from_generation')!=active_generation():return
    info.update(state='staged',stale_database=True,check_error=reason);info.pop('checked_at',None)
    generation=STATE/'generations'/info['generation']
    write_staged(generation,info)

def stage_build(req):
    root,report=load_build(req.get('build_id',''));mode=req.get('database_mode')
    if mode not in ('fresh','import','copy-current'):raise ValueError('Choose a fresh database, imported SQL, or a copy of the active database')
    name=checked_name(req.get('database','xidb'));base=active_generation();dump=STATE/'import.sql'
    if mode=='copy-current':
        previous=current();name=json.loads((previous/'deployment.json').read_text())['database']
        dump=RUN/'previous.sql'
        status('backing_up','Copying the active database before preparing the selected build…')
        dump_database(previous,dump)
    if mode!='fresh' and not dump.is_file():raise ValueError('Import a database SQL or SQL.gz file first')
    generation=STATE/'generations'/str(uuid.uuid4());generation.mkdir(parents=True)
    staged=generation/'server';creds=None
    status('copying','Staging exact jemalloc build '+report['build_id'][:8]+' and its source files…')
    snapshot_source(root,staged,recover_build_binaries=False)
    if tree_fingerprint(staged)!=report['content_sha256']:raise ValueError('Copied build does not match the successful build receipt')
    try:
        mesh_assets=prepare_meshes(staged,report.get('selected_source',{}))
        status('building_database','Building a fresh database from this build’s SQL…' if mode=='fresh' else 'Importing the selected database into an isolated generation…')
        creds=initialize_database(generation,name) if mode=='fresh' else import_database(generation,dump,name)
        before=account_counts(name,creds) if mode!='fresh' else None
        if mode == 'copy-current' and report.get('solo_world'):
            # Preserve the active world's gameplay overrides when adding solo to a copy.
            for setting in ('main.lua', 'map.lua'):
                existing = previous / 'server/settings' / setting
                if existing.is_file():
                    shutil.copy2(existing, staged / 'settings' / setting)
        write_network(staged,name,creds)
        prepare_database(staged,name,creds,'fresh' if mode=='fresh' else 'update')
        if report.get('solo_world') or mode == 'import' or (mode == 'copy-current' and is_solo_deployment(previous)):
            prepare_world_database(staged, bool(report.get('solo_world')), name, creds)
        counts=account_counts(name,creds)
        if before is not None and counts!=before:raise RuntimeError('Account or character counts changed while preparing the database; active deployment kept')
        if req.get('local_zones',True):sql("UPDATE zone_settings SET zoneip='127.0.0.1',zoneport=54230;",creds['game'],'lsb',name)
        info=source_info(staged)
        if info['expected_client']!=report['source']['expected_client']:raise ValueError('Database preparation changed the build’s expected client version')
        info.update(format=2,state='staged',generation=generation.name,build_id=report['build_id'],build=report,
                    mesh_assets=mesh_assets,
                    selected_source=report.get('selected_source',{}),database=name,database_mode=mode,
                    database_input_sha256=(file_sha256(dump) if mode!='fresh' else None),
                    accounts=counts['accounts'],characters=counts['chars'],created_at=time.time(),
                    staged_from_generation=base,local_zones=req.get('local_zones',True),client_pair=req.get('client_pair',{}),
                    binaries={n:report['binaries'][n]['sha256'] for n in required_programs(root)},
                    staged_content_sha256=tree_fingerprint(staged),staged_fingerprint_version=PAYLOAD_FINGERPRINT_VERSION)
    finally:
        if creds is not None:stop_database(creds)
        else:stop_children()
        if mode=='copy-current':dump.unlink(missing_ok=True)
    cancelled();write_staged(generation,info)
    status('staged','Exact build and database staged. Check the staged pair before deploying it.',deployment=info)

def staged_pair(req):
    generation_id=req.get('generation','')
    if not re.fullmatch(r'[0-9a-f-]{36}',generation_id):raise ValueError('Choose a staged generation')
    generation=STATE/'generations'/generation_id;path=generation/'deployment.json'
    if not path.is_file():raise ValueError('The selected staged generation is no longer available')
    info=json.loads(path.read_text())
    if info.get('generation')!=generation_id or not req.get('build_id') or info.get('build_id')!=req['build_id']:
        raise ValueError('The selected staged generation does not match this build')
    pointer=STATE/'staged.json'
    if not pointer.is_file() or json.loads(pointer.read_text()).get('generation')!=generation_id:raise ValueError('The staged pair changed. Review the latest staged build and database.')
    if active_generation()==generation_id:raise ValueError('This build and database are already deployed')
    return generation,info

def check_staged(req):
    generation,info=staged_pair(req);root=generation/'server';creds=None
    check_solo_build_revision(info.get('build') or {})
    if info.get('stale_database'):raise ValueError('The active database changed after this copy was staged. Stage its database again to preserve newer progress.')
    info['state']='staged';info.pop('checked_at',None);info.pop('check_error',None)
    write_staged(generation,info)
    status('checking_staged','Checking the staged source, jemalloc binaries and database…')
    try:
        if tree_fingerprint(root,version=info.get('staged_fingerprint_version',1))!=info.get('staged_content_sha256'):raise ValueError('Staged source or runtime files changed; stage the build again')
        validate_binaries(root);binaries=validate_jemalloc(root)
        if binaries!=info['build']['binaries']:raise ValueError('Staged binaries do not match the exact successful jemalloc build')
        if {n:binaries[n]['sha256'] for n in required_programs(root)}!=info['binaries']:raise ValueError('Staged binary receipt is inconsistent')
        if source_info(root)['expected_client']!=info['expected_client']:raise ValueError('Staged source expects a different client')
        prepare_meshes(root,info.get('selected_source',{}),download=False)
        creds=start_database(generation)
        counts=account_counts(info['database'],creds)
        if counts!={'accounts':info['accounts'],'chars':info['characters']}:raise ValueError('Staged database counts changed; stage the database again')
        command(['mariadb-check',cnf('lsb',creds['game']),'--check','--databases',info['database']],timeout=3600)
    except Exception as error:
        info['check_error']=str(error);write_staged(generation,info);raise
    finally:
        if creds is not None:stop_database(creds)
        else:stop_children()
    cancelled();info.update(state='checked',checked_at=time.time());write_staged(generation,info)
    status('staged_checked','Staged source, all required jemalloc programs and database checks passed. Ready to deploy.',deployment=info)
    return generation,info

def deploy_staged(req):
    generation,info=staged_pair(req)
    if info.get('state')!='checked':raise ValueError('Check the staged build and database before deploying')
    if active_generation()!=info.get('staged_from_generation'):raise ValueError('The active deployment changed after staging. Stage this build and database again.')
    generation,info=check_staged(req)
    cancelled();previous=active_generation()
    atomic(STATE/'active.json',dict(current=generation.name,previous=previous))
    status('ready','Build '+info['build_id'][:8]+' and its checked database deployed. The previous server and database are retained.',deployment=info)

def validate_binaries(root, programs=None):
    # Retain the loader's evidence even when validation fails before any server
    # process or database starts. Previously capture_output discarded the only
    # useful missing-library names from both the UI and support export.
    LOGS.mkdir(parents=True,exist_ok=True)
    failures=[]
    report=LOGS/'dependencies.log'
    report.write_text('Server dependency check (Linux '+ARCH_LABEL+')\n')
    def record(name, detail):
        with report.open('a') as out:out.write('\n'+name+'\n'+detail[-16384:]+'\n')
    programs=required_programs(root) if programs is None else tuple(programs)
    for name in programs:
        cancelled()
        file=root/name
        if not file.is_file():
            reason=('Missing xi_profile. Use Repair missing profile service for this deployment.' if name=='xi_profile' else 'Missing '+name+'. Choose Build imported revision and deploy.')
            record(name,reason);failures.append(reason);continue
        with file.open('rb') as f:header=f.read(64)
        if len(header)<20 or header[:5]!=b'\x7fELF\x02' or header[5]!=1 or int.from_bytes(header[18:20],'little')!=ELF_MACHINE:
            reason=name+' must be a Linux '+ARCH_LABEL+' executable. Rebuild the imported source in this app.'
            record(name,reason);failures.append(reason);continue
        # A build that came with its launcher is mounted read-only, with its modes already right.
        if file.stat().st_mode&0o777!=0o755:os.chmod(file,0o755)
        try:
            result=subprocess.run(['ldd',str(file)],capture_output=True,text=True,errors='replace',timeout=30,env=dict(os.environ,LC_ALL='C'))
        except subprocess.TimeoutExpired:
            reason=name+': library check timed out after 30 seconds'
            record(name,reason);failures.append(reason);continue
        details=result.stdout+result.stderr
        record(name,'ldd exit='+str(result.returncode)+'\n'+details)
        missing=sorted(set(re.findall(r'^\s*(\S+)\s+=>\s+not found\s*$',details,re.M)))
        if missing:
            failures.append(name+': missing '+', '.join(missing));continue
        if 'not found' in details:
            # Also preserve versioned ABI failures (GLIBC/GLIBCXX), which cannot
            # safely be repaired by aliasing one library version to another.
            lines=[' '.join(line.split()) for line in details.splitlines() if 'not found' in line]
            failures.append(name+': '+ '; '.join(lines)[:1500]);continue
        if result.returncode:
            # glibc ldd returns 1 for valid static executables too. Accept those
            # only after readelf independently confirms no dynamic dependencies.
            static=False
            if 'not a dynamic executable' in details or 'statically linked' in details:
                try:
                    elf=subprocess.run(['readelf','-lW','-dW',str(file)],capture_output=True,text=True,errors='replace',timeout=30,env=dict(os.environ,LC_ALL='C'))
                    static=elf.returncode==0 and 'INTERP' not in elf.stdout and '(NEEDED)' not in elf.stdout
                    record(name,'readelf exit='+str(elf.returncode)+'\n'+elf.stdout+elf.stderr)
                except subprocess.TimeoutExpired:pass
            if not static:failures.append(name+': library check failed (exit '+str(result.returncode)+')')
    if failures:
        record('Summary','\n'.join(failures))
        raise ValueError('Server dependency check failed: '+'; '.join(failures)+'. Update server runtime and build tools, then retry deployment. If unavailable library versions remain, rebuild the same imported revision. See Server operation log for dependency details.')
    record('Summary','PASS: all '+('four' if len(programs)==4 else str(len(programs)))+' Linux '+ARCH_LABEL+' server executables passed dependency validation')

def credentials(generation):
    file=generation/'database-credentials.json'
    if not file.exists():atomic(file,dict(root=secrets.token_hex(24),game=secrets.token_hex(24)))
    data=json.loads(file.read_text());secret_values.extend(data.values());return data

def cnf(user,password):
    file=RUN/(user+'.cnf');file.write_text('[client]\nuser='+user+'\npassword='+password+'\nsocket='+str(RUN/'mysql.sock')+'\n');os.chmod(file,0o600);return '--defaults-extra-file='+str(file)

def sql(text, password='', user='root', database=None):
    args=['mariadb',cnf(user,password),'--batch','--skip-column-names','--local-infile=0']
    if database:args.append(checked_name(database))
    result=subprocess.run(args,input=text,text=True,capture_output=True,timeout=60)
    if result.returncode:
        safe=result.stderr
        for value in secret_values:safe=safe.replace(value,'[redacted]')
        raise RuntimeError('Database command failed: '+safe[-1200:])
    return result.stdout

def start_database(generation, network=False):
    global database
    if database is not None:
        if database.process.poll() is None:raise RuntimeError('The previous database is still saving. Wait for it to close, then try again.')
        database=None
    data=generation/'database';fresh=not (data/'mysql').is_dir();creds=credentials(generation)
    interrupted=not fresh and (generation/'database-open.json').is_file()
    if fresh:
        data.mkdir(parents=True,exist_ok=True)
        command(['mariadb-install-db','--no-defaults','--datadir='+str(data),'--auth-root-authentication-method=normal','--skip-test-db','--user=root'],timeout=180)
    args=['mariadbd','--no-defaults','--user=root','--datadir='+str(data),'--socket='+str(RUN/'mysql.sock'),'--pid-file='+str(RUN/'mysql.pid'),'--log-error='+str(LOGS/'database.log'),'--skip-log-bin','--innodb-buffer-pool-size=256M','--innodb-use-native-aio=0']
    if network:args+=['--bind-address=127.0.0.1','--port='+str(DB_PORT)]
    else:args+=['--skip-networking']
    log=(LOGS/'database-console.log').open('ab');p=subprocess.Popen(args,stdout=log,stderr=log,start_new_session=True);log.close();children.append(p)
    database=OwnedDatabase(p,generation)
    if interrupted:
        print('Previous database session did not close normally. Waiting for its log recovery.',flush=True)
        status('recovering_database','Recovering the world after an interrupted stop. Keep LSB open…')
    deadline=time.monotonic()+(DATABASE_RECOVERY_SECONDS if interrupted else 90)
    while time.monotonic()<deadline:
        cancelled()
        if p.poll() is not None:
            database=None;children.remove(p)
            raise RuntimeError('MariaDB exited during startup. See Server database log.')
        try:sql('SELECT 1;',password='' if fresh else creds['root']);break
        except (RuntimeError,subprocess.TimeoutExpired):time.sleep(.3)
    else:raise RuntimeError('MariaDB did not become ready')
    if fresh:
        hosts=sql("SELECT Host FROM mysql.user WHERE User='root';").splitlines()
        statements=[]
        for host in hosts:statements.append("ALTER USER 'root'@'"+host.replace("'","''")+"' IDENTIFIED BY '"+creds['root']+"';")
        statements.append("DELETE FROM mysql.global_priv WHERE User=''; FLUSH PRIVILEGES;")
        sql('\n'.join(statements))
    database.ready=True
    return creds

def stop_database(creds):
    """Stop writers, close the database, and report success only after its exit."""
    try:stop_commands()
    finally:close_database(creds)

def clean_dump(source, target):
    # Strip dump-generated DEFINER ownership only from executable comment lines;
    # never rewrite INSERT data, stored strings, database names or client versions.
    with source.open('rb') as inp,target.open('wb') as out:
        for line in inp:
            if line.lstrip().startswith(b'/*!'):
                line=re.sub(rb'DEFINER\s*=\s*`[^`]*`@`[^`]*`',b'',line)
            out.write(line)
            cancelled()

def import_database(generation, dump, name):
    name=checked_name(name);creds=initialize_database(generation,name)
    cleaned=RUN/'import.sql';clean_dump(dump,cleaned)
    try:
        with cleaned.open('rb') as stream:command(['mariadb',cnf('lsb',creds['game']),'--binary-mode','--local-infile=0',name],stdin=stream,timeout=3600)
    finally:cleaned.unlink(missing_ok=True)
    return creds

def account_counts(name,creds):
    tables=set(sql('SHOW TABLES;',creds['game'],'lsb',name).splitlines())
    if not {'accounts','chars','zone_settings'}.issubset(tables):raise ValueError('The database is missing accounts, chars or zone_settings')
    return {t:int(sql('SELECT COUNT(*) FROM `'+t+'`;',creds['game'],'lsb',name)) for t in ('accounts','chars')}

def server_env():
    # The map server ends itself when its main loop misses two seconds. A handheld waking from sleep, a busy
    # processor or a slow memory card can take longer than that, and nothing is wrong with the world.
    return dict(os.environ,XI_MAIN_INACTIVITY_WATCHDOG_PERIOD='60000')

def write_network(root,name,creds):
    folder=root/'settings';folder.mkdir(exist_ok=True)
    for default in (folder/'default').glob('*.lua'):
        if not (folder/default.name).exists():shutil.copy2(default,folder/default.name)
    file=folder/'network.lua';text=file.read_text()
    values={'SQL_HOST':"'127.0.0.1'",'SQL_PORT':str(DB_PORT),'SQL_LOGIN':"'lsb'",'SQL_PASSWORD':"'"+creds['game']+"'",'SQL_DATABASE':"'"+name+"'",'LOGIN_AUTH_IP':"'127.0.0.1'",'LOGIN_DATA_IP':"'127.0.0.1'",'LOGIN_VIEW_IP':"'127.0.0.1'",'ZMQ_IP':"'127.0.0.1'"}
    for key,value in values.items():
        text,count=re.subn(r'(?m)^(\s*'+key+r'\s*=)[^\n]*',lambda m:m[1]+' '+value+',',text)
        if count!=1:raise ValueError('Cannot safely configure network setting '+key)
    file.write_text(text)

def current():
    p=STATE/'active.json'
    if not p.exists():raise ValueError('Deploy the existing server and SQL backup first')
    value=json.loads(p.read_text());return STATE/'generations'/value['current']

def dump_database(generation,target,capture_counts=False):
    meta=json.loads((generation/'deployment.json').read_text());creds=None
    temporary=target.with_name(target.name+'.'+str(uuid.uuid4())+'.part')
    try:
        try:
            creds=start_database(generation)
            counts=account_counts(meta['database'],creds) if capture_counts else None
            with temporary.open('xb') as out:
                os.chmod(temporary,0o600)
                command(['mariadb-dump',cnf('root',creds['root']),'--single-transaction','--routines','--triggers','--events','--hex-blob',meta['database']],stdout=out)
                out.flush();os.fsync(out.fileno())
        finally:
            if creds is not None:stop_database(creds)
            else:stop_children()
        cancelled();temporary.replace(target)
        return counts
    finally:temporary.unlink(missing_ok=True)

def restore_database(req,dump=None):
    previous=current();meta=json.loads((previous/'deployment.json').read_text())
    name=checked_name(meta['database']);dump=STATE/'import.sql' if dump is None else dump
    if not dump.is_file():raise ValueError('Import the existing server database as SQL or SQL.gz first')
    generation=STATE/'generations'/str(uuid.uuid4());generation.mkdir(parents=True)
    root=generation/'server';creds=None
    status('copying','Copying the current server revision for database restore…')
    snapshot_deployment(previous/'server',root);validate_binaries(root)
    binaries={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in required_programs(root)}
    if binaries!=meta.get('binaries'):raise ValueError('Current server binaries do not match the deployment record; active deployment kept')
    status('importing_database','Restoring SQL into a separate database generation…')
    try:
        creds=import_database(generation,dump,name)
        counts=account_counts(name,creds);write_network(root,name,creds)
        prepare_world_database(root, bool((meta.get('build') or {}).get('solo_world')), name, creds)
        local_zones=meta.get('local_zones',req.get('local_zones',True))
        if local_zones:sql("UPDATE zone_settings SET zoneip='127.0.0.1',zoneport=54230;",creds['game'],'lsb',name)
        info=dict(meta)
        info.update(generation=generation.name,accounts=counts['accounts'],characters=counts['chars'],created_at=time.time(),updated=False,local_zones=local_zones,restored_from_generation=previous.name,restored_checkpoint=req.get('checkpoint_id'))
        atomic(generation/'deployment.json',info)
    finally:
        if creds is not None:stop_database(creds)
        else:stop_children()
    cancelled()
    atomic(STATE/'active.json',dict(current=generation.name,previous=previous.name))
    status('ready','Database restored with the same server revision. The previous server and database are retained.',deployment=info)


CHECKPOINT_MAX_BYTES=16*1073741824

def checkpoint_root():
    root=STATE/'checkpoints'
    if root.is_symlink():raise ValueError('Checkpoint storage cannot be a symlink')
    root.mkdir(parents=True,exist_ok=True)
    return root

def checkpoint_record(identifier):
    if not isinstance(identifier,str) or not re.fullmatch(r'[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}',identifier):raise ValueError('Select a completed database checkpoint')
    folder=checkpoint_root()/identifier
    if folder.is_symlink() or not folder.is_dir():raise ValueError('Missing database checkpoint')
    for name in ('receipt.json','database.sql.gz'):
        path=folder/name
        if path.is_symlink() or not path.is_file():raise ValueError('Incomplete database checkpoint')
    if (folder/'receipt.json').stat().st_size>65536:raise ValueError('Invalid checkpoint receipt')
    receipt=json.loads((folder/'receipt.json').read_text())
    if receipt.get('format')!=1 or receipt.get('checkpoint_id')!=identifier:raise ValueError('Invalid checkpoint receipt')
    if not isinstance(receipt.get('bytes'),int) or receipt['bytes']<=0 or receipt['bytes']!=(folder/'database.sql.gz').stat().st_size:raise ValueError('Checkpoint file size changed')
    if not isinstance(receipt.get('sql_bytes'),int) or not 0<receipt['sql_bytes']<=CHECKPOINT_MAX_BYTES:raise ValueError('Invalid checkpoint SQL size')
    if not isinstance(receipt.get('sha256'),str) or not re.fullmatch('[a-f0-9]{64}',receipt['sha256']):raise ValueError('Invalid checkpoint digest')
    if not isinstance(receipt.get('created_at'),(int,float)) or receipt['created_at']<=0:raise ValueError('Invalid checkpoint date')
    return folder,receipt

def checkpoint_compatibility(generation,meta):
    # SQL definitions catch schema revisions even in legacy imports without a
    # recorded build ID. Credentials/network settings differ across restores.
    schema=generation/'server/sql'
    if schema.is_symlink() or not schema.is_dir():raise ValueError('Missing deployed SQL definitions')
    return dict(database=meta['database'],expected_client=meta.get('expected_client'),build_id=meta.get('build_id'),
                binaries=meta.get('binaries'),schema_sha256=tree_fingerprint(schema))

def prune_checkpoints(keep):
    if type(keep) is not int or keep not in (2,3,5,10):raise ValueError('Keep 2, 3, 5 or 10 database checkpoints')
    completed=[]
    for folder in checkpoint_root().iterdir():
        try:_,receipt=checkpoint_record(folder.name);completed.append((receipt['created_at'],folder.name,folder))
        except (ValueError,OSError,KeyError,json.JSONDecodeError):continue
    for _,_,folder in sorted(completed,reverse=True)[keep:]:shutil.rmtree(folder)

def create_checkpoint(req):
    keep=req.get('checkpoint_keep',5)
    if type(keep) is not int or keep not in (2,3,5,10):raise ValueError('Keep 2, 3, 5 or 10 database checkpoints')
    generation=current();meta=json.loads((generation/'deployment.json').read_text())
    identifier=str(uuid.uuid4());root=checkpoint_root();pending=root/(identifier+'.new');pending.mkdir(mode=0o700)
    dump=pending/'database.sql'
    try:
        status('backing_up','Saving a database checkpoint; waiting for a clean database shutdown…')
        counts=dump_database(generation,dump,capture_counts=True)
        if not 0<dump.stat().st_size<=CHECKPOINT_MAX_BYTES:raise ValueError('Invalid checkpoint database size')
        compatibility=checkpoint_compatibility(generation,meta)
        compressed=pending/'database.sql.gz';total=dump.stat().st_size;done=0;next_update=0
        with dump.open('rb') as src,compressed.open('xb') as raw:
            os.chmod(compressed,0o600)
            with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as out:
                while block:=src.read(1048576):
                    cancelled();out.write(block);done+=len(block)
                    if done>=next_update:
                        status('compressing','Compressing database checkpoint · '+str(done//1048576)+' / '+str(total//1048576)+' MiB');next_update=done+16*1048576
            raw.flush();os.fsync(raw.fileno())
        receipt=dict(format=1,checkpoint_id=identifier,created_at=time.time(),generation=generation.name,
                     compatibility=compatibility,accounts=counts['accounts'],characters=counts['chars'],
                     bytes=compressed.stat().st_size,sql_bytes=total,sha256=file_sha256(compressed))
        atomic(pending/'receipt.json',receipt);dump.unlink();cancelled();pending.replace(root/identifier)
        # Old saves are removed only after a new complete checkpoint is published.
        prune_checkpoints(keep)
        status('ready','Database checkpoint saved. Keeping the newest '+str(keep)+' checkpoints.',checkpoint=receipt)
        return receipt
    finally:
        if pending.exists():shutil.rmtree(pending)

def restore_checkpoint(req):
    folder,receipt=checkpoint_record(req.get('checkpoint_id'))
    generation=current();meta=json.loads((generation/'deployment.json').read_text())
    if checkpoint_compatibility(generation,meta)!=receipt.get('compatibility'):
        raise ValueError('This checkpoint belongs to a different server build or schema. Restore its full working-combination backup, or deploy the matching build first.')
    compressed=folder/'database.sql.gz'
    if file_sha256(compressed)!=receipt['sha256']:raise ValueError('Checkpoint checksum failed; current database kept')
    target=RUN/('checkpoint-'+str(uuid.uuid4())+'.sql')
    try:
        status('verifying','Verifying and expanding the selected database checkpoint…')
        count=0;next_update=0
        with gzip.open(compressed,'rb') as src,target.open('xb') as out:
            os.chmod(target,0o600)
            while block:=src.read(1048576):
                cancelled();count+=len(block)
                if count>receipt['sql_bytes'] or shutil.disk_usage(RUN).free<256*1048576:raise ValueError('Checkpoint exceeds its recorded size or there is not enough free space')
                out.write(block)
                if count>=next_update:status('verifying','Expanding checkpoint · '+str(count//1048576)+' / '+str(receipt['sql_bytes']//1048576)+' MiB');next_update=count+16*1048576
            out.flush();os.fsync(out.fileno())
        if count!=receipt['sql_bytes']:raise ValueError('Checkpoint SQL size did not match; current database kept')
        invalidate_database_stage('Restoring a checkpoint changed the active database. Prepare its database again.')
        cancelled();restore_database(req,dump=target)
    finally:target.unlink(missing_ok=True)

def deploy(req):
    source=source_root(INPUT);name=checked_name(req.get('database','xidb'));updating=req['action']=='update'
    previous=current() if updating else None
    dump=STATE/'import.sql'
    if updating:
        name=json.loads((previous/'deployment.json').read_text())['database'];dump=RUN/'previous.sql'
        status('backing_up','Saving a complete database copy before staging the update…');dump_database(previous,dump)
    if not dump.is_file():raise ValueError('Import the existing server database as SQL or SQL.gz first')
    generation=STATE/'generations'/str(uuid.uuid4());generation.mkdir(parents=True)
    root=generation/'server'
    status('copying','Staging an independent server copy…');snapshot_source(source,root,recover_build_binaries=not req.get('build',False))
    if updating:
        previous_solo = is_solo_deployment(previous)
        for f in (previous/'server/settings').glob('*.lua'):
            if not previous_solo or f.name != 'zz_handheld_solo.lua':
                shutil.copy2(f,root/'settings'/f.name)
    build_report=build(root,int(req.get('jobs',2))) if req.get('build',False) else None
    validate_binaries(root)
    identity=req.get('source_identity',{})
    mesh_assets=prepare_meshes(root,identity)
    status('importing_database','Importing SQL into a separate database generation…')
    creds=import_database(generation,dump,name)
    try:
        before=account_counts(name,creds);write_network(root,name,creds)
        if req.get('local_zones',True):sql("UPDATE zone_settings SET zoneip='127.0.0.1',zoneport=54230;",creds['game'],'lsb',name)
        if updating:
            status('updating_database','Applying this source revision’s database updates to the staged copy…')
            prepare_python(root)
            configure_tools(root)
            # dbtool uses TCP credentials, while this staging database has no TCP listener.
            # Inject the private socket using a small process-local connector wrapper.
            wrapper=Path(__file__).with_name('db_update.py')
            config=RUN/'update-credentials.json';atomic(config,dict(database=name,password=creds['game']));os.chmod(config,0o600)
            try:command([root/'.venv/bin/python',wrapper,root,RUN/'mysql.sock',config],cwd=root,timeout=3600)
            finally:config.unlink(missing_ok=True)
            after=account_counts(name,creds)
            if after!=before:raise RuntimeError('Account or character counts changed during the update; active deployment kept')
        prepare_world_database(root, bool((build_report or {}).get('solo_world')), name, creds)
        info=source_info(root)
        if build_report is not None:info['build']=build_report
        info.update(format=1,generation=generation.name,database=name,selected_source=identity,mesh_assets=mesh_assets,accounts=before['accounts'],characters=before['chars'],created_at=time.time(),updated=updating,local_zones=req.get('local_zones',True),client_pair=req.get('client_pair',{}),binaries={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in required_programs(root)})
        atomic(generation/'deployment.json',info)
    finally:stop_database(creds)
    old=json.loads((STATE/'active.json').read_text()).get('current') if (STATE/'active.json').exists() else None
    cancelled()
    atomic(STATE/'active.json',dict(current=generation.name,previous=old))
    status('ready','Server and database deployed. The previous generation is retained.',deployment=info)

def profile_compile_entries(root):
    """The deployed build inputs, excluding binary output, caches and large maps."""
    excluded={'.git','.venv','venv','build','logs','log','mysql','node_modules','android-build.json'}
    def walk(folder):
        for path in sorted(folder.iterdir()):
            cancelled()
            if path.name in excluded or generated_build_path(root,path):continue
            if path.parent==root and (path.name in ALL_PROCESSES or path.name in ('navmeshes','ximeshes') or path.suffix in ('.cert','.key')):continue
            if path.is_symlink():raise ValueError('Deployed compile source contains a symbolic link: '+path.relative_to(root).as_posix())
            if path.is_dir():yield path;yield from walk(path)
            elif path.is_file():yield path
            else:raise ValueError('Unsupported deployed compile source file')
    yield from walk(root)

def profile_source_fingerprint(root):
    digest=hashlib.sha256()
    for path in profile_compile_entries(root):
        digest.update(('directory\0' if path.is_dir() else 'file\0').encode()+path.relative_to(root).as_posix().encode()+b'\0')
        if path.is_file():digest.update(bytes.fromhex(file_sha256(path)))
    return digest.hexdigest()

def profile_path(generation,name,required=False):
    """All repair paths are fixed app-owned files; never follow imported links."""
    if generation.is_symlink() or not generation.is_dir():raise ValueError('Invalid profile repair generation')
    path=generation
    for piece in name.split('/'):
        if piece in ('','.','..'):raise ValueError('Invalid profile repair path')
        path=path/piece
        if path.is_symlink():raise ValueError('Profile repair contains a symbolic link')
    if path.exists() and not path.is_file():raise ValueError('Invalid profile repair file')
    if required and not path.is_file():raise ValueError('Missing profile repair file '+name)
    return path

def recover_profile_repair(generation):
    journal=profile_path(generation,'profile-repair-pending.json')
    if not journal.exists():return
    transaction=json.loads(journal.read_text())
    if transaction.get('format')!=1 or transaction.get('generation')!=generation.name:raise ValueError('Invalid profile repair journal')
    before=transaction['old_metadata_sha256'];after=transaction['new_metadata_sha256']
    metadata=profile_path(generation,'deployment.json',True)
    if file_sha256(metadata) not in (before,after):raise ValueError('Deployment changed during profile repair; recovery stopped')
    new_metadata=transaction['new_metadata']
    serialized=json.dumps(new_metadata,indent=2).encode()
    if hashlib.sha256(serialized).hexdigest()!=after:raise ValueError('Changed profile repair deployment receipt')
    for name,expected in transaction['old_binaries'].items():
        if name not in PROCESSES or file_sha256(profile_path(generation,'server/'+name,True))!=expected:
            raise ValueError('An existing server binary changed during profile repair')
    if set(transaction['old_binaries'])!=set(PROCESSES):raise ValueError('Incomplete profile repair binary receipt')
    payload=profile_path(generation,'profile-repair-new.bin')
    target=profile_path(generation,'server/xi_profile')
    expected=transaction['binary_sha256']
    if target.exists():
        if file_sha256(target)!=expected:raise ValueError('Profile binary changed during repair; recovery stopped')
    else:
        if not payload.is_file() or file_sha256(payload)!=expected:raise ValueError('Missing or changed compiled profile recovery file')
        os.chmod(payload,0o755);payload.replace(target)
    # Only the binary and its receipt are published. No database command, source
    # update, active-pointer change or rewrite of the original build takes place.
    if file_sha256(metadata)!=after:atomic(metadata,new_metadata)
    atomic(generation/'profile-repair.json',transaction['receipt'])
    journal.unlink()
    payload.unlink(missing_ok=True)

def repair_profile(req):
    generation=current()
    if not req.get('generation') or req['generation']!=generation.name:raise ValueError('The active deployment changed; select its profile repair again')
    recover_profile_repair(generation)
    root=generation/'server';metadata=profile_path(generation,'deployment.json',True)
    info=json.loads(metadata.read_text())
    if 'xi_profile' not in required_programs(root):raise ValueError('This legacy source does not require a profile service')
    if profile_path(generation,'server/xi_profile').exists():
        validate_binaries(root);evidence=validate_jemalloc(root,('xi_profile',))
        if info.get('binaries',{}).get('xi_profile')!=evidence['xi_profile']['sha256']:
            raise ValueError('Existing profile binary does not match its deployment receipt')
        status('ready','Profile service is already installed and verified. Start the managed server.',deployment=info)
        return
    jobs=checked_jobs(req.get('jobs',info.get('build',{}).get('jobs',2)))
    previous={name:file_sha256(profile_path(generation,'server/'+name,True)) for name in PROCESSES}
    if any(info.get('binaries',{}).get(name)!=value for name,value in previous.items()):
        raise ValueError('Current server binaries do not match the deployment receipt; profile repair stopped')
    validate_binaries(root,PROCESSES)
    old_metadata=metadata.read_bytes();source_hash=profile_source_fingerprint(root)
    workspace=STATE/'profile-repair-work';staged=workspace/'server'
    if workspace.is_symlink():raise ValueError('Invalid profile repair workspace')
    if workspace.exists():shutil.rmtree(workspace)
    staged.mkdir(parents=True)
    status('copying','Copying the deployed source to build only the missing profile service…')
    for path in profile_compile_entries(root):
        destination=staged/path.relative_to(root)
        if path.is_dir():destination.mkdir(parents=True,exist_ok=True)
        else:shutil.copy2(path,destination)
    if profile_source_fingerprint(staged)!=source_hash:raise ValueError('Deployed source changed while copying profile build inputs')
    report=build(staged,jobs,targets=('xi_profile',),report_path=LOGS/'profile-repair-report.json')
    receipt=dict(format=1,state='passed',generation=generation.name,program='xi_profile',
                 original_build_id=info.get('build_id'),source_sha256=source_hash,
                 source_fingerprint_scope='deployed-compile-inputs-v1',jobs=jobs,allocator='jemalloc',
                 binary=report['binaries']['xi_profile'],patches=report['patches'],
                 build_hook_sha256=report['build_hook_sha256'],finished_at=time.time())
    cancelled()
    if current()!=generation or metadata.read_bytes()!=old_metadata or profile_source_fingerprint(root)!=source_hash:
        raise ValueError('Active deployment changed during profile compilation; nothing installed')
    if previous!={name:file_sha256(profile_path(generation,'server/'+name,True)) for name in PROCESSES}:
        raise ValueError('An existing server binary changed during profile compilation; nothing installed')
    target=profile_path(generation,'server/xi_profile')
    if target.exists():raise ValueError('Profile binary appeared during compilation; nothing installed')
    payload=profile_path(generation,'profile-repair-new.bin')
    with (staged/'xi_profile').open('rb') as source,payload.open('wb') as output:
        shutil.copyfileobj(source,output);output.flush();os.fsync(output.fileno())
    if file_sha256(payload)!=receipt['binary']['sha256']:raise ValueError('Compiled profile copy failed verification')
    updated=dict(info,binaries=dict(info['binaries'],xi_profile=receipt['binary']['sha256']),profile_repair=receipt)
    transaction=dict(format=1,generation=generation.name,old_metadata_sha256=hashlib.sha256(old_metadata).hexdigest(),
                     new_metadata_sha256=hashlib.sha256(json.dumps(updated,indent=2).encode()).hexdigest(),
                     new_metadata=updated,old_binaries=previous,binary_sha256=receipt['binary']['sha256'],receipt=receipt)
    cancelled();atomic(generation/'profile-repair-pending.json',transaction)
    recover_profile_repair(generation)
    status('ready','Profile service built with jemalloc and installed. Existing server programs and database retained. Start the managed server.',deployment=updated)

def ensure_ports(programs=PROCESSES):
    ports=[(13306,socket.SOCK_STREAM),(54231,socket.SOCK_STREAM),(54230,socket.SOCK_STREAM),(54001,socket.SOCK_STREAM),(54002,socket.SOCK_STREAM),(54003,socket.SOCK_STREAM),(54230,socket.SOCK_DGRAM)]
    if 'xi_profile' in programs:ports.extend([(51220,socket.SOCK_STREAM),(51240,socket.SOCK_STREAM)])
    for port,kind in ports:
        with socket.socket(socket.AF_INET,kind) as s:
            # Finished connections of the session before can linger for a minute.
            # They must not delay a restart. A port that is still served stays refused.
            if kind==socket.SOCK_STREAM:s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            try:s.bind(('127.0.0.1',port))
            except OSError:raise RuntimeError('Port '+str(port)+' is in use. Stop the other server app or Termux server before starting this server.')

class Owner:
    """Notice that the launcher is gone, even when it was killed without warning.

    A Steam Deck launcher holds an exclusive lock on this file for as long as it lives.
    Steam ends a game by killing its whole process tree, so the server runs outside that
    tree and closes the world by itself. Android never creates the file.
    """
    def __init__(self,path,grace=15,clock=time.monotonic):
        self.path=path;self.grace=grace;self.clock=clock;self.since=None
    def gone(self):
        try:descriptor=os.open(self.path,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
        except OSError:return False
        try:
            fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.since=None;return False
        finally:os.close(descriptor)
        # Allow a quick restart of the launcher without closing the world.
        if self.since is None:self.since=self.clock()
        return self.clock()-self.since>=self.grace

class StartupProgress:
    """Read only this start's log bytes; an open login socket is not world readiness."""
    def __init__(self, logs, programs=PROCESSES):
        self.programs=tuple(programs)
        self.logs=logs;self.ready=set();self.stages={};self.recent=[]
        self.offsets={};self.identities={};self.fragments={};self.oversized=set()
        for name in self.programs:
            path=logs/(name+'.log')
            try:
                info=path.stat();self.offsets[name]=info.st_size;self.identities[name]=(info.st_dev,info.st_ino)
            except FileNotFoundError:self.offsets[name]=0

    def _line(self, name, raw):
        line=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',raw.decode('utf-8',errors='replace')).strip()
        # The selected LSB processes report this only after markLoaded, including
        # xi_map after all NPC/mob scripts. Accept each process's own marker.
        role=name.removeprefix('xi_')
        if re.fullmatch(r'(?:\[[^\]\r\n]*\]\s*)*The '+role+r'-server is ready to work(?: after [0-9]+(?:\.[0-9]+)? seconds)?\.\.\.(?:\s+\(markLoaded:[0-9]+\))?',line):
            self.ready.add(name);message=role+': Ready'
        else:
            # Only startup progress belongs in the live summary; leave arbitrary
            # game output (including character/account details) in its normal log.
            found=re.search(r'(?:^|\]\s*)(?:do_init: |luautils: )?((?:[Ll]oading |Initializing engine|Lua initializing|Waiting for |Finished waiting for |Removing expired database variables)[^\r\n]*)',line)
            if not found:return
            stage=re.sub(r'\s+\([A-Za-z_][A-Za-z_0-9]*:\d+\)$','',found[1])[:200]
            self.stages[name]=stage;message=role+': '+stage
        if not self.recent or self.recent[-1]!=message:self.recent=(self.recent+[message])[-12:]

    def poll(self):
        for name in self.programs:
            path=self.logs/(name+'.log')
            try:
                with path.open('rb') as log:
                    info=os.fstat(log.fileno());identity=(info.st_dev,info.st_ino)
                    if identity!=self.identities.get(name,identity) or info.st_size<self.offsets[name]:
                        self.offsets[name]=0;self.fragments.pop(name,None);self.oversized.discard(name)
                        self.ready.discard(name);self.stages.pop(name,None)
                    self.identities[name]=identity;log.seek(self.offsets[name])
                    data=log.read(256*1024);self.offsets[name]=log.tell()
            except FileNotFoundError:continue
            parts=(self.fragments.get(name,b'')+data).split(b'\n')
            for line in parts[:-1]:
                if name not in self.oversized and len(line)<=8192:self._line(name,line)
                self.oversized.discard(name)
            tail=parts[-1]
            if len(tail)>8192:self.oversized.add(name)
            self.fragments[name]=b'' if name in self.oversized else tail

    def snapshot(self, elapsed, port_ready):
        pending=[name for name in self.programs if name not in self.ready]
        focus='xi_map' if 'xi_map' in pending else next(iter(pending),None)
        stage=(self.stages.get(focus,'Waiting for '+focus.removeprefix('xi_')+' readiness') if focus else
               'Waiting for the login port' if not port_ready else 'All server scripts loaded')
        return dict(elapsed_seconds=int(elapsed),ready_processes=[name for name in self.programs if name in self.ready],
                    pending_processes=pending,stage=stage,recent_lines=self.recent[:],login_port_reachable=port_ready)

def startup_experiments(generation):
    """Performance trials default to off and belong to the world that chose them."""
    values=dict(mesh_receipt=0,read_ahead=0)
    try:
        path=STATE/'solo-rules.json'
        if path.is_file() and not path.is_symlink() and path.stat().st_size<65536:
            saved=json.loads(path.read_text())
            if saved.get('generation')==generation.name:
                for name,choices in (('mesh_receipt',(0,1)),('read_ahead',(0,2,4))):
                    if saved.get('values',{}).get(name) in choices:values[name]=saved['values'][name]
    except (OSError,ValueError,AttributeError):pass
    return values

def save_timing(startup_timing,summary):
    try:startup_timing.publish(LOGS/'startup-timing.json',summary)
    except OSError:pass  # Diagnostics never decide whether the world can run.
    print('Startup: '+summary['outcome']+' after '+str(summary['total_seconds'])+'s — '+
          ', '.join(step['name']+' '+str(step['seconds'])+'s' for step in summary['steps']),flush=True)

def stop_workers(workers):
    """Let the map finish its final character and zone saves before any kill."""
    for _,p in workers:
        if p.poll() is None:
            try:os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError:pass
    deadline=time.monotonic()+WORKER_STOP_SECONDS
    for name,p in workers:
        try:p.wait(timeout=max(.1,deadline-time.monotonic()))
        except subprocess.TimeoutExpired:
            print(name+' did not stop within '+str(WORKER_STOP_SECONDS)+' seconds and was ended.',flush=True)
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=5)

def notify_map_rules():
    """Wake the map's local request directory after a rule change was committed."""
    folder=RUN/'squad-ui'
    if folder.is_dir() and not folder.is_symlink():
        pending=folder/'rules.new';pending.write_text('changed\n');pending.replace(folder/'rules.json')

def solo_session(generation,meta,creds):
    """Services for this world's own solo format, which can be older than the app."""
    from solo_world import WorldSession, migrations, rules
    query=lambda statement:sql(statement,creds['game'],'lsb',meta['database'])
    deployed=(meta.get('build') or {}).get('solo_world')
    if type(deployed) is not int:deployed=0
    if deployed>=7 and not migrations.saved_schema_ready(query):
        raise RuntimeError('This world is missing its solo tables. In Build step 3, prepare its database again, then check and deploy the staged pair.')
    store=rules.RuleStore(query,STATE,generation.name,meta.get('staged_from_generation') or meta.get('restored_from_generation'),notify_map_rules)
    return WorldSession(query,deployed,store)

def yield_to_game(requested):
    """The server keeps running as it is if this cannot be applied."""
    if not requested:return dict(requested=False)
    try:
        import play_priority
        return play_priority.apply([p.pid for p in children if p.poll() is None])
    except (OSError,ValueError) as error:return dict(requested=True,error=type(error).__name__)

def serve(game_first=True):
    import startup_timing
    timing=startup_timing.StartupTiming()
    generation=current();recover_profile_repair(generation);root=generation/'server'
    meta=json.loads((generation/'deployment.json').read_text())
    check_solo_build_revision(meta.get('build') or {})
    programs=required_programs(root);validate_binaries(root);ensure_ports(programs);timing.step('Check server programs')
    # Applied only to the active generation, never its reusable compiled build.
    # Failure to install optional diagnostics must not prevent gameplay.
    try:
        spec=importlib.util.spec_from_file_location('lsb_zone_entry_trace',Path(__file__).with_name('zone_entry_trace.py'))
        trace=importlib.util.module_from_spec(spec);spec.loader.exec_module(trace)
        print(trace.install(root),flush=True)
    except (OSError,ValueError) as error:print('Zone-entry trace installation skipped: '+type(error).__name__,flush=True)
    # Experiments are read before the database opens, from the last start's summary.
    experiments=startup_experiments(generation)
    mesh_assets=prepare_meshes(root,meta.get('selected_source',{}),receipt=experiments['mesh_receipt'] and STATE/'mesh-receipts'/(generation.name+'.json'))
    timing.step('Check map files');timing.note(experiments=experiments)
    if mesh_assets:
        for name,receipt in mesh_assets.items():
            previous=meta.get('mesh_assets',{}).get(name,{})
            if receipt.get('provenance')=='existing-assets':
                # Retain acquisition history without claiming that subsequently
                # edited/custom assets still equal the downloaded revision.
                origin=previous.get('installed_from') or {key:previous[key] for key in ('repository','commit','provenance','compatibility_source') if key in previous}
                if origin.get('commit'):receipt['installed_from']=origin
        meta.update(mesh_assets=mesh_assets,meshes=source_info(root)['meshes'])
        atomic(generation/'deployment.json',meta)
    invalidate_database_stage('The active server was started after this database copy was staged. Stage its database again.')
    status('starting','Starting the managed server…',deployment=meta)
    from read_ahead import ReadAhead
    warm=ReadAhead(root,experiments['read_ahead'])
    if experiments['read_ahead']:warm.start()
    try:creds=start_database(generation,True)
    except BaseException:warm.stop();raise
    timing.step('Open database')
    workers=[]
    world = None
    outcome='stopped before ready'
    try:
        if (meta.get('build') or {}).get('solo_world'):
            world=solo_session(generation,meta,creds)
            world.start()
            timing.step('Catch up solo world')
        progress=StartupProgress(LOGS,programs)
        for name in programs:
            log=(LOGS/(name+'.log')).open('ab')
            p=subprocess.Popen([str(root/name)],cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,env=server_env(),start_new_session=True)
            log.close();children.append(p);workers.append((name,p))
        timing.step('Start server processes')
        owner=Owner(RUN/'owner.lock')
        ready=False;port_ready=False;profile_ready='xi_profile' not in programs;profile_ports=set();started=time.monotonic();last_report=None;last_report_at=0
        while True:
            cancelled()
            if owner.gone():raise InterruptedError('The launcher closed; the world was saved')
            for name,p in workers:
                if p.poll() is not None:raise RuntimeError(name+' exited with code '+str(p.returncode)+'. See Server logs.')
            if not ready:
                progress.poll()
                # One successful probe is enough for this start. Opening and
                # immediately closing TLS login connections on every tick fills
                # newer connect-server logs with handshake warnings.
                if not port_ready:
                    try:
                        with socket.create_connection(('127.0.0.1',54231),timeout=.3):pass
                        port_ready=True
                    except OSError:pass
                if not profile_ready:
                    for port in (51220,51240):
                        if port not in profile_ports:
                            try:
                                with socket.create_connection(('127.0.0.1',port),timeout=.3):pass
                                profile_ports.add(port)
                            except OSError:pass
                    profile_ready=len(profile_ports)==2
                now=time.monotonic();elapsed=now-started;report=progress.snapshot(elapsed,port_ready)
                timing.process_ready(report['ready_processes']);timing.map_stage(progress.stages.get('xi_map'))
                if 'xi_profile' in programs:
                    report.update(profile_ports_reachable=sorted(profile_ports),profile_ready=profile_ready)
                    if not report['pending_processes'] and not profile_ready:report['stage']='Waiting for profile and IRC ports'
                ready=not report['pending_processes'] and port_ready and profile_ready
                if ready:
                    timing.step('Load scripts and zones');timing.note(read_ahead=warm.stop(),peak_memory_kib={name:startup_timing.peak_memory(p.pid) for name,p in workers})
                    timing.note(game_first=yield_to_game(game_first))
                    outcome='ready';save_timing(startup_timing,timing.summary(outcome))
                    status('running','Server ready — all scripts loaded. You can connect now.',deployment=meta,startup=report)
                elif elapsed>STARTUP_TIMEOUT_SECONDS:
                    waiting=', '.join(report['pending_processes']) or ('the login port' if not port_ready else 'profile ports 51220 and 51240')
                    raise RuntimeError('Server startup was not confirmed within 30 minutes; waiting for '+waiting+'. Last stage: '+report['stage']+'. See Server operation log.')
                else:
                    # Refresh elapsed time while a large script-loading stage is
                    # quiet, but avoid rewriting status on every supervisor tick.
                    signature=(report['stage'],tuple(report['ready_processes']),tuple(report['recent_lines']),port_ready,profile_ready)
                    if signature!=last_report or now-last_report_at>=2:
                        message='Starting server: '+report['stage']+' ('+str(int(elapsed))+'s). Wait for “Server ready” before connecting.'
                        status('starting',message,deployment=meta,startup=report);last_report=signature;last_report_at=now
            if world is not None:
                world.service()
            time.sleep(.5)
    finally:
        # Stop game writers before shutting down their database.
        warm.stop()
        if outcome!='ready':save_timing(startup_timing,timing.summary(outcome))
        try:status('stopping','Saving characters and stopping the server…',deployment=meta)
        except OSError:pass  # A full disk must not prevent clean database shutdown.
        stop_workers(workers)
        try:
            if world is not None:
                world.stop()
        finally:
            stop_database(creds)

def main():
    for p in (STATE,RUN,LOGS):p.mkdir(parents=True,exist_ok=True)
    req=json.loads((RUN/'request.json').read_text());action=req.get('action')
    if action not in ('deploy','update','start','backup','rollback','inspect','restore-db','create-account','list-players','set-password','build-source','adopt-build','stage-build','check-staged','deploy-staged','repair-profile','install-build-cache','create-checkpoint','restore-checkpoint'):raise ValueError('Unknown server action')
    checked_jobs(req.get('jobs',2))
    def stop_requested(*_):(RUN/'stop').touch()
    signal.signal(signal.SIGTERM,stop_requested)
    if action=='inspect':
        info=source_info(source_root(INPUT));status('inspected','Selected source expects client '+info['expected_client']+'. Meshes: '+', '.join(k+(' present' if v else ' missing') for k,v in info['meshes'].items()),source=info)
    elif action=='install-build-cache':
        command(['apt-get','update'],env=dict(os.environ,DEBIAN_FRONTEND='noninteractive'))
        command(['apt-get','install','-y','--no-install-recommends','ccache'],env=dict(os.environ,DEBIAN_FRONTEND='noninteractive'))
        status('ready','Compiler cache installed. Future builds retain up to 2 GiB of reusable objects.')
    elif action=='repair-profile':repair_profile(req)
    elif action=='build-source':build_source(req)
    elif action=='adopt-build':adopt_build(req)
    elif action=='stage-build':stage_build(req)
    elif action=='check-staged':check_staged(req)
    elif action=='deploy-staged':deploy_staged(req)
    elif action in ('deploy','update'):deploy(req)
    elif action=='restore-db':restore_database(req)
    elif action=='create-checkpoint':create_checkpoint(req)
    elif action=='restore-checkpoint':restore_checkpoint(req)
    elif action=='create-account':
        invalidate_database_stage('An account operation changed the active database. Stage its database again.')
        from accounts import create_account
        generation=current()
        try:result=create_account(sys.modules[__name__],generation,sys.stdin.buffer)
        except InterruptedError:
            status('stopped','Account operation stopped. Check whether the account exists before retrying.');return
        except Exception as error:
            # Insertion can commit before a metadata write or database shutdown
            # fails. The caller must not mistake this error for an SQL rollback.
            raise RuntimeError(str(error)+' Check whether the account exists before retrying.') from None
        status('ready','Account created. Use it to sign in to the managed server.',**result)
    elif action=='list-players':
        from accounts import list_players
        status('ready','Accounts and characters read.',players=list_players(sys.modules[__name__],current()))
    elif action=='set-password':
        invalidate_database_stage('An account operation changed the active database. Stage its database again.')
        from accounts import set_password
        set_password(sys.modules[__name__],current(),sys.stdin.buffer)
        status('ready','Password changed.')
    elif action=='start':serve(req.get('game_first') is not False)
    elif action=='backup':
        dump_database(current(),STATE/'export.sql')
        status('ready','Full database backup is ready to export')
    elif action=='rollback':
        pointer=json.loads((STATE/'active.json').read_text());previous=pointer.get('previous')
        if not previous or not (STATE/'generations'/previous/'deployment.json').is_file():raise ValueError('No complete previous deployment is available')
        atomic(STATE/'active.json',dict(current=previous,previous=pointer['current']));status('ready','Previous server and database restored together')

if __name__=='__main__':
    # Report an outcome only after every process, database last, has exited.
    try:
        try:main()
        finally:stop_children()
    except InterruptedError:status('stopped','Server stopped')
    except Exception as e:status('error',str(e));sys.exit(1)
