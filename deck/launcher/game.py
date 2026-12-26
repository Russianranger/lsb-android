"""The game: check and copy its files, prepare its Windows environment, and start it."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import urllib.request
import uuid

from . import store
from .host import Job

CLIENT, RECORD = store.GAME / 'client', store.GAME / 'client.json'
KEY_NAMES = ('ffxi.dll', 'ffximain.dll', 'polcore.dll', 'polcoreeu.dll', 'xiloader.exe')
# The newest loader that the bundled world accepts.
LOADER = dict(version='2.2.0', url='https://github.com/LandSandBoat/xiloader/releases/download/v2.2.0/xiloader.exe', sha256='aec6c0686cf3b2fe65247b818fe44f89fb18fc175e8ebd3ba3b7cf099988f504')
PHASES = {
    'preparing_prefix': 'Preparing the Windows environment', 'checking_graphics': 'Checking the graphics driver', 'initializing_client': 'Preparing the game',
    'checking_loader_dependencies': 'Checking the loader', 'starting_loader': 'Signing in', 'waiting_for_login': 'Signing in',
    'login_message_received': 'Signed in. Final Fantasy XI is starting', 'game_start_requested': 'Final Fantasy XI is starting',
    'game_module_loaded': 'Final Fantasy XI is starting', 'client_registry': 'Preparing the game', 'client_activate_pol': 'Checking PlayOnline',
    'client_activate_ffxi': 'Checking Final Fantasy XI', 'configuring_controller': 'The controller setup is open',
}


class ChoiceNeeded(ValueError):
    """More than one PlayOnline version was found."""
    def __init__(self, choices):
        super().__init__('Choose the PlayOnline version to use')
        self.choices = choices


def sha256(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require_x86(path):
    with open(path, 'rb') as stream:
        head = stream.read(64)
        if len(head) == 64 and head[:2] == b'MZ':
            stream.seek(struct.unpack_from('<I', head, 60)[0])
            header = stream.read(26)
            if header[:6] == b'PE\0\0\x4c\x01' and header[24:] == b'\x0b\x01':
                return
    raise ValueError(Path(path).name + ' is not a 32-bit Windows file')


def child(folder, name):
    try:
        return next((entry for entry in folder.iterdir() if entry.name.lower() == name.lower()), None)
    except OSError:
        return None


def patch_cache(path):
    return any(part.lower() == 'patchfiles' for part in path.parts)


def inspect(root, core='', report=lambda text, fraction: None):
    """Find one complete PlayOnline and FFXI installation below root, like core/ClientInspector.java."""
    root, found, files, size = Path(root), {}, 0, 0
    for folder, folders, names in os.walk(root, onerror=lambda error: (_ for _ in ()).throw(error)):
        if len(Path(folder).relative_to(root).parts) > 64:
            raise ValueError('The game folder is nested too deeply')
        for name in folders + names:
            if os.path.islink(os.path.join(folder, name)):
                raise ValueError('The game folder contains a link: ' + name)
        for name in names:
            files += 1
            size += os.path.getsize(os.path.join(folder, name))
            if name.lower() in KEY_NAMES:
                found.setdefault(name.lower(), []).append(Path(folder, name))
            if files % 2000 == 0:
                report(f'Looking at the game files · {files:,}', None)

    def single(name, required=True):
        choices = found.get(name, [])
        if not choices and not required:
            return None
        if len(choices) != 1:
            raise ValueError(f'Expected one {name}, found {len(choices)}. Choose a folder with one complete installation of PlayOnline and Final Fantasy XI.')
        return choices[0]
    main, entry = single('ffximain.dll'), single('ffxi.dll')
    if main.parent != entry.parent:
        raise ValueError('FFXi.dll and FFXiMain.dll are in different folders')
    game, rom = main.parent, child(main.parent, 'ROM')
    if rom is None or not rom.is_dir() or not any(rom.iterdir()):
        raise ValueError('The ROM folder of Final Fantasy XI is missing. The installation is not complete.')
    cores = sorted(found.get('polcore.dll', []) + found.get('polcoreeu.dll', []), key=lambda path: (patch_cache(path), str(path)))
    if not cores:
        raise ValueError('PlayOnline is missing. Choose the folder that contains both PlayOnlineViewer and FINAL FANTASY XI.')
    relative = [path.relative_to(root).as_posix() for path in cores]
    if core:
        if core not in relative:
            raise ValueError('The chosen PlayOnline version is not there')
        chosen = cores[relative.index(core)]
    else:
        usable = [path for path in cores if not patch_cache(path)]
        if len(usable) != 1:
            raise ChoiceNeeded(relative)
        chosen = usable[0]
    pol = viewer_root(root, chosen)
    executable = child(pol, 'pol.exe')
    if executable is None:
        raise ValueError('pol.exe is missing beside the chosen PlayOnline version')
    if pol == game:
        raise ValueError('PlayOnline and Final Fantasy XI must have separate folders')
    loaders = found.get('xiloader.exe', [])
    loader = child(pol, 'xiloader.exe') if len(loaders) > 1 else single('xiloader.exe', required=False)
    for path in filter(None, (main, entry, chosen, executable, loader)):
        require_x86(path)
    name = lambda path: path.relative_to(root).as_posix() if path != root else '.'
    region = 'EU' if chosen.name.lower() == 'polcoreeu.dll' else 'US' if child(game, 'ToolsUS') else 'JP' if child(game, 'Tools') else 'US'
    keys = {}
    for path in filter(None, (chosen, entry, main, loader, executable)):
        report('Reading ' + path.name, None)
        keys[name(path)] = sha256(path)
    return dict(region=region, pol=name(pol), core=name(chosen), game=name(game), loader=name(loader) if loader else '', key_files=keys, files=files, bytes=size)


def viewer_root(root, core):
    folder = core.parent
    if folder.name.lower() == 'com' and folder.parent.name.lower() == 'viewer':
        return folder.parent.parent
    candidate = folder
    while candidate != root and root in candidate.parents:
        if child(candidate, 'pol.exe'):
            return candidate
        if candidate.name.lower() == 'patchfiles':
            break
        candidate = candidate.parent
    return folder


def record():
    return store.read(RECORD)


def installed():
    return bool(record().get('key_files')) and store.present(CLIENT)


def prepared():
    return installed() and bool(record().get('generation')) and record().get('prepared') == record()['generation']


def register(report, region='', core=''):
    """Describe the files in place. A new description needs a new preparation."""
    facts = inspect(CLIENT, core, report)
    if region:
        facts['region'] = region
    if not facts['loader']:
        report('Downloading the loader', None)
        target = CLIENT / facts['pol'] / 'xiloader.exe'
        fetch_loader(target)
        facts['loader'] = target.relative_to(CLIENT).as_posix()
        facts['key_files'][facts['loader']] = LOADER['sha256']
    facts.update(format=1, generation=str(uuid.uuid4()))
    store.write(RECORD, facts)
    return facts


def fetch_loader(target):
    with urllib.request.urlopen(urllib.request.Request(LOADER['url'], headers={'User-Agent': 'lsb-deck'}), timeout=60) as answer:
        data = answer.read(8 << 20)
    if hashlib.sha256(data).hexdigest() != LOADER['sha256']:
        raise ValueError('The loader that was downloaded is not the expected one')
    pending = target.with_name(target.name + '.new')
    pending.write_bytes(data)
    pending.replace(target)


def replace_client(folder):
    """Put a complete new copy of the game files in place and drop the old one."""
    old = CLIENT.with_name('client.old')
    store.remove(old)
    if CLIENT.exists():
        CLIENT.rename(old)
    Path(folder).rename(CLIENT)
    store.remove(old)


def copy_client(source, report):
    """Copy an installation from another place on this device."""
    source, target = Path(source), store.GAME / 'incoming/client'
    facts = None
    try:
        facts = inspect(source, report=report)
    except ChoiceNeeded:
        pass
    total = facts['bytes'] if facts else store.folder_size(source)
    if store.free_space() < total + (1 << 30):
        raise ValueError(f'About {(total >> 30) + 2} GB of free space is needed')
    store.remove(target.parent)
    target.parent.mkdir(parents=True)
    done = 0

    def copy(first, second):
        nonlocal done
        shutil.copyfile(first, second)
        done += os.path.getsize(second)
        report(f'Copying the game files · {done / 1e9:.1f} of {total / 1e9:.1f} GB', done / max(1, total))
        return second
    try:
        shutil.copytree(source, target, copy_function=copy)
        replace_client(target)
    finally:
        store.remove(target.parent)


def manifest():
    facts = record()
    data = {key: facts[key] for key in ('generation', 'region', 'pol', 'core', 'game', 'loader', 'key_files')}
    data.update(format=1, inventory_sha256=hashlib.sha256(json.dumps(facts['key_files'], sort_keys=True).encode()).hexdigest())
    store.write(store.GAME / 'session/client-manifest.json', data)
    return data


def request(action, **fields):
    manifest()
    return dict(format=1, engine='native', renderer='host', session_id=str(uuid.uuid4()), action=action, audio=fields.pop('audio', True), **fields)


def say(status):
    return status.get('message') or PHASES.get(status.get('phase'), 'Preparing the Windows environment'), None


def prepare(report):
    """Make the Windows environment for these game files: a few system files, and PlayOnline's registration."""
    if store.free_space() < 1 << 30:
        raise ValueError('About 1 GB of free space is needed')
    (store.GAME / 'logs/client-initialization.json').unlink(missing_ok=True)
    try:
        Job('game', request('initialize', audio=False)).wait(report, say)
    except RuntimeError as error:
        result = store.read(store.GAME / 'logs/client-initialization.json')
        raise RuntimeError(result.get('error') or str(error)) from None
    if store.read(store.GAME / 'logs/client-initialization.json').get('status') != 'passed':
        raise RuntimeError('The game files could not be registered')
    store.write(RECORD, {**record(), 'prepared': record()['generation']})


def renew():
    """Forget the Windows environment, for example after a new Wine. The game files and their USER folder stay."""
    facts = record()
    facts.pop('prepared', None)
    store.write(RECORD, facts)
    store.remove(store.GAME / 'prefix.old')
    # The folder itself is mounted by the next sandbox, so only its content goes.
    for entry in (store.GAME / 'prefix').iterdir():
        store.remove(entry)


# FFXI numbers the buttons of an Xbox pad itself: 0 B, 1 X, 2 Y, 3 A, 4 to 7 the cross, 8 LB, 9 LT, 11 RB, 12 RT, 14 Start, 15 Back.
PADS = {'xbox': '8,9,13,12,10,0,1,3,2,15,-1,-1,14,-33,-33,32,32,-36,-36,35,35,6,7,5,4,11,-1',
        'japanese': '8,9,13,12,10,3,1,0,2,15,-1,-1,14,-33,-33,32,32,-36,-36,35,35,6,7,5,4,11,-1'}
MENUS = {'small': (1280, 800), 'medium': (1024, 640), 'large': (800, 500)}


def game_settings(settings):
    pad = PADS.get(settings['controller'])
    if pad and settings['chord'] == 'rb':
        pad = pad[:-len('11,-1')] + '-1,-1'   # RB opens the companion panels instead of taking a screenshot
    values = {'0000': 6, '0007': 1, '0011': 2, '0017': 1, '0018': 2, '0019': 1, '0021': 1, '0022': 0, '0029': 20, '0035': 1, '0036': 2}
    if pad:
        # Enabled, rumble, sliders, hat switches, also while inactive, XInput. The companion panels need "inactive" off.
        values.update(padmode000=f"1,{int(settings['rumble'])},0,0,0,1", padsin000=pad)
    if settings['menu_size'] in MENUS:
        values['0037'], values['0038'] = MENUS[settings['menu_size']]
    return values


def launch(settings):
    """Start the game with the saved sign-in. The caller follows the returned job."""
    fields = dict(audio=settings['audio'], display_profile=settings['display'], borderless=True, dxvk_hud=settings['fps'], dxvk_version=settings['dxvk'],
                  game_settings=game_settings(settings))
    if settings['frame_rate'] != 'client':
        fields['frame_rate'] = settings['frame_rate']
    for name in ('startup_trace', 'frame_profile'):
        if settings[name]:
            fields[name] = True
    return Job('game', request('launch', **fields), f"LSBLOGIN1\n127.0.0.1\n{settings['account']}\n{settings['password']}\n".encode('ascii'))


def failure(job):
    """Why the game did not start, or ended badly, in plain words where there are some."""
    result, status = store.read(store.GAME / 'logs/client-launch.json'), job.status()
    result = result if result.get('session_id') == job.session else {}
    error = status.get('error') or ''
    if result.get('failure_reason') and result.get('message'):
        words = result['message']
    elif 'login_message_seen' in (result.get('events') or ()) and not result.get('process', {}).get('window'):
        words = 'The sign-in worked, but the game closed again. ' + error
    else:
        words = error or job.log(4) or 'The game ended before its window opened'
    # The shared code speaks of the Android app's button.
    words = re.sub(r'[;,.]? *(open|and)? *(attach|send|export) (the )?(new )?Diagnostics[^.]*\.?', '', words, flags=re.I).strip().rstrip('.')
    return words + '. Help → “Save a report” has the details.'


def configure_controller():
    """FFXI's own controller tool, for a layout of one's own."""
    return Job('game', request('gamepad-config', audio=False))


def version():
    """The client version, when patch.ver is readable. Newer clients encrypt it."""
    try:
        text = child(CLIENT / record()['game'], 'patch.ver').read_bytes()[:4096].decode('latin-1')
        return (re.search(r'\d{8}_\d+', text) or [''])[0]
    except (OSError, KeyError, AttributeError):
        return ''
