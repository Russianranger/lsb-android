"""The world: prepare it, start and stop it, accounts, saved points in time and the solo rules."""
import importlib.util
import re
import time

from . import host, store
from .host import Job

RUN, STATE = store.WORLD / 'run', store.STATE
JOBS = ('', 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH', 'GEO', 'RUN')
PLAYERS = store.LAUNCHER / 'players.json'


def active():
    """The deployment record of the world in use, or an empty one."""
    current = store.read(STATE / 'active.json').get('current')
    if not isinstance(current, str) or not re.fullmatch(r'[0-9a-f-]{36}', current):
        return {}
    return store.read(STATE / 'generations' / current / 'deployment.json')


def build():
    return store.read(store.BUILD / 'android-build.json')


def map_folders():
    """What the server tools call the map files that the bundled world needs."""
    spec = importlib.util.spec_from_file_location('meshes', store.APP / 'server/meshes.py')
    meshes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(meshes)
    source = build().get('selected_source') or {}
    return [f'{kind}-{pin}' for known in meshes.COMPATIBILITY if known['source'] == f"{source.get('repository')}@{source.get('commit')}" for kind, pin in known['pins'].items()]


def update_available():
    """This version of LSB brings a newer world than the one in use. After going back a version, the newer world stays."""
    used, bundled = active(), build()
    if not used.get('build_id') or not bundled.get('build_id') or used['build_id'] == bundled['build_id']:
        return False
    return bundled.get('finished_at', 0) > (used.get('build') or {}).get('finished_at', 0)


def alive():
    return host.locked(RUN / 'world.lock')


def status():
    return store.read(RUN / 'status.json') if alive() else {}


def ready():
    return status().get('phase') == 'running'


def start():
    if not alive():
        if host.ask('world-start') != 'ok':
            raise RuntimeError('The world could not start: ' + log_end('world-start.log'))


WORDS = {'preparing_meshes': 'Getting the map files', 'backing_up': 'Copying your world', 'copying': 'Copying the world server', 'building_database': 'Building the database',
         'importing_database': 'Bringing your world in', 'updating_database': 'Updating your world', 'staged': 'Checking the new world', 'checking_staged': 'Checking the new world',
         'staged_checked': 'Checking the new world', 'starting': 'The world is waking up', 'running': 'The world is ready', 'stopping': 'Saving the world', 'closing_database': 'Saving the last changes',
         'recovering_database': 'Repairing the world after an interrupted stop', 'compressing': 'Packing the backup', 'verifying': 'Checking the backup', 'ready': 'Done'}


def say(status):
    """What manager.py is doing, in few and plain words, and how far it is where it counts."""
    message, phase = status.get('message') or '', status.get('phase')
    text = WORDS.get(phase, message) or 'Working…'
    if phase == 'building_database' and message.startswith('Importing'):
        text = 'Bringing your world in'
    if found := re.search(r'Downloading \w+: (\d+) MiB', message):
        text = f'Downloading the map files, {int(found[1]) * 1048576 // 1000000} MB so far'
    elif found := re.search(r': (\d+) MiB checked', message):
        text = f'Unpacking the map files, {int(found[1]) * 1048576 // 1000000} MB so far'
    amount = re.search(r'(\d+)(?: MiB)? / (\d+) MiB', message)
    return text, int(amount[1]) / max(1, int(amount[2])) if amount else None


def log_end(name):
    try:
        return (store.LAUNCHER / 'logs' / name).read_text(errors='replace').strip()[-300:]
    except OSError:
        return 'no log'


def wait_ready(report, timeout=900):
    """Start the world if nobody did, and wait until a character can enter. The last start tells how long that takes."""
    asleep, pace = not alive(), store.LAUNCHER / 'start.json'
    usual = store.read(pace).get('seconds', 40)
    start()
    began, seen = time.monotonic(), False
    while (spent := time.monotonic() - began) < timeout:
        now = status()
        if now.get('phase') == 'running':
            if asleep:
                store.write(pace, dict(seconds=round(spent, 1)))
            return
        seen = seen or bool(now)
        if not alive() and (seen or time.monotonic() - began > 15):
            last = store.read(RUN / 'status.json')
            raise RuntimeError(last.get('message') or 'The world stopped while it was starting')
        report(say(now)[0] if now else 'The world is waking up', min(.97, spent / max(1, usual)) if asleep else None)
        time.sleep(.2)
    raise RuntimeError('The world is still loading. Look at its log before the next try.')


def stop(report=None, timeout=900):
    """Save and stop. Everything a player did is in the database when this returns."""
    if not alive():
        return
    end, again = time.monotonic() + timeout, 0
    while alive() and time.monotonic() < end:
        if time.monotonic() > again:   # asking twice does no harm
            host.send('world-stop')
            again = time.monotonic() + 10
        if report:
            report('Saving the world', None)
        time.sleep(.1)


def request(report, action, secret=None, **fields):
    if alive():
        raise RuntimeError('Stop the world first')
    job = Job('world', dict(action=action, solo_world=True, **fields), secret)
    return job.wait(report, say)


def prepare(report, mode, client_version=''):
    """Turn the compiled world that came with LSB into this device's world: fresh, import or copy-current."""
    receipt = build()
    if receipt.get('state') != 'passed':
        raise RuntimeError('The world server in this folder is incomplete. Run install.sh again.')
    pair = dict(client_version=client_version) if client_version else {}
    staged = request(report, 'stage-build', build_id=receipt['build_id'], database_mode=mode, database='xidb', local_zones=True, client_pair=pair)
    generation = staged['deployment']['generation']
    for action in ('check-staged', 'deploy-staged'):
        request(report, action, build_id=receipt['build_id'], generation=generation)
    prune()
    return refresh_players(report)


def prune():
    """Keep the world in use and the one before it. Older copies only take space."""
    pointer = store.read(STATE / 'active.json')
    keep = {pointer.get('current'), pointer.get('previous')}
    for folder in (STATE / 'generations').glob('*'):
        if pointer.get('current') and folder.name not in keep and re.fullmatch(r'[0-9a-f-]{36}', folder.name):
            store.remove(folder)


def refresh_players(report):
    players = request(report, 'list-players').get('players', [])
    store.write(PLAYERS, dict(generation=active().get('generation'), players=players))
    return players


def players():
    saved = store.read(PLAYERS)
    return saved.get('players', []) if saved.get('generation') == active().get('generation') else []


def account_request(report, action, account, password):
    """create-account or set-password. The password travels through a pipe only."""
    check_login(account, password)
    request(report, action, secret=f'LSBACCOUNT1\n{account}\n{password}\n'.encode('ascii'))
    refresh_players(report)


def check_login(account, password):
    if not 1 <= len(account) <= 16 or not 1 <= len(password) <= 32 or any(not ' ' <= c <= '~' for c in account + password):
        raise ValueError('Use up to 16 characters for the name and up to 32 for the password: letters, digits and simple signs.')


# --- Points in time -----------------------------------------------------------------------------------------------
def checkpoints():
    found = []
    for receipt in (STATE / 'checkpoints').glob('*/receipt.json'):
        saved = store.read(receipt)
        if saved.get('format') == 1 and isinstance(saved.get('created_at'), (int, float)):
            saved['fits'] = saved.get('compatibility', {}).get('build_id') == active().get('build_id')
            found.append(saved)
    return sorted(found, key=lambda saved: -saved['created_at'])


def save_point(report, keep):
    request(report, 'create-checkpoint', checkpoint_keep=keep)


def restore_point(report, identifier):
    request(report, 'restore-checkpoint', checkpoint_id=identifier)
    prune()
    refresh_players(report)


def point_due(days):
    """Is it time for the regular copy? Never without a world."""
    if not days or not active():
        return False
    newest = next(iter(checkpoints()), None)
    return newest is None or time.time() - newest['created_at'] > days * 86400 - 3600


# --- Solo rules ----------------------------------------------------------------------------------------------------
class Rules:
    """The same list and the same two files that the Android launcher uses (SoloRulesEditor.java)."""
    EFFECTS = {'now': 'Takes effect at once.', 'next': 'Takes effect from the next defeat.', 'recall': 'Takes effect when you next call a mate.',
               'market': 'Takes effect with the next market delivery.'}

    def __init__(self):
        self.rules = store.read(store.APP / 'server/solo_world/modules/handheld_solo/rules.json').get('rules', [])
        self.generation = active().get('generation', '')
        applied, wanted = store.read(STATE / 'solo-rules.json'), store.read(STATE / 'solo-rules-pending.json')
        self.applied = applied.get('values') or {} if applied.get('generation') == self.generation else {}
        self.message = applied.get('message', '') if applied.get('generation') == self.generation else ''
        self.pending = wanted.get('values') or {} if wanted.get('generation') == self.generation else {}

    def value(self, rule):
        return self.pending.get(rule['id'], self.applied.get(rule['id'], rule['default']))

    def change(self, rule, value):
        self.pending = {**self.pending, rule['id']: value}
        store.write(STATE / 'solo-rules-pending.json', dict(generation=self.generation, values=self.pending))

    def changed(self):
        return sum(self.value(rule) != rule['default'] for rule in self.rules)


def zone(name):
    """The server's Southern_San_dOria and RuLude_Gardens as people write them."""
    return re.sub(r'(?<=[a-z])(?=[A-Z])', '’', name.replace('_', ' '))


def describe(character):
    job = JOBS[character['job']] if 0 < character.get('job', 0) < len(JOBS) else ''
    return ' · '.join(filter(None, (f"Level {character['level']} {job}".strip() if job else '', zone(character.get('zone', '')))))


def summary(status):
    """One short line for the rail."""
    phase = status.get('phase', '')
    return {'running': ('World ready', 'accent'), 'stopping': ('Saving…', 'gold')}.get(phase, ('World starting…', 'gold') if phase else ('World asleep', 'muted'))


def expected_client():
    return active().get('expected_client') or build().get('source', {}).get('expected_client', '')

