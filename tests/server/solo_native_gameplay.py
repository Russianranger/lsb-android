"""Run the stock map/world test engine with the modules and a real player database."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.request

from meshes import COMPATIBILITY, REPOSITORIES


FIXTURES = {
    'solo_squad_world_integration.lua': 'systems/handheld_squad_live.lua',
    'solo_gathering_integration.lua': 'systems/handheld_solo_gathering.lua',
    'solo_nms_integration.lua': 'systems/handheld_solo_nms.lua',
    'solo_ventures_integration.lua': 'systems/handheld_ventures.lua',
    'solo_charreq_integration.lua': 'packets/c2s/handheld_charreq.lua',
    'solo_quest_waits_integration.lua': 'systems/handheld_quest_waits.lua',
    'solo_artifact_armor_integration.lua': 'systems/handheld_artifact_armor.lua',
    'solo_guild_contracts_integration.lua': 'systems/handheld_guild_contracts.lua',
    'solo_guild_stock_integration.lua': 'systems/handheld_guild_stock.lua',
    'solo_battlefield_exit_integration.lua': 'systems/handheld_battlefield_exit.lua',
    'solo_world_rules_integration.lua': 'systems/handheld_world_rules.lua',
    'solo_nms_schedule_integration.lua': 'systems/handheld_solo_nms_schedule.lua',
    'solo_squad_plans_integration.lua': 'systems/handheld_squad_plans.lua',
    'solo_encounters_integration.lua': 'systems/handheld_encounters.lua',
    'solo_instances_integration.lua': 'systems/handheld_instances.lua',
    'solo_pankration_integration.lua': 'systems/handheld_pankration.lua',
    'upstream/battlefield_entry.lua': 'systems/battlefield/handheld_entry.lua',
    'upstream/battlefield_monarch_linn_cooldown.lua': 'systems/battlefield/handheld_monarch_linn_cooldown.lua',
    'upstream/battlefield_monarch_linn_enm.lua': 'systems/battlefield/handheld_monarch_linn_enm.lua',
    'upstream/battlefield_monarch_linn_quest.lua': 'systems/battlefield/handheld_monarch_linn_quest.lua',
}
# Two upstream files write one test for every battle in a list.
GENERATED = {'handheld_monarch_linn_cooldown.lua': 5, 'handheld_monarch_linn_enm.lua': 9}
ZONES = ('West_Ronfaure', 'East_Ronfaure', 'Ghelsba_Outpost', 'Southern_San_dOria',
         'Port_San_dOria', 'Yuhtunga_Jungle', 'Attohwa_Chasm', 'Northern_San_dOria',
         'Lower_Jeuno', 'Port_Jeuno', 'Upper_Jeuno', 'Aht_Urhgan_Whitegate', 'Wajaom_Woodlands',
         'Mhaura', 'Selbina', 'Heavens_Tower', 'Windurst_Walls', 'Monarch_Linn',
         # Restricted battles and instances
         'Horlais_Peak', 'Leujaoam_Sanctum', 'Caedarva_Mire', 'Alzadaal_Undersea_Ruins', 'Nyzul_Isle',
         'Zhayolm_Remnants', 'Bhaflau_Remnants', 'Dynamis-San_dOria', 'Dynamis-Valkurm', 'Arrapago_Reef',
         'The_Ashu_Talif', 'Nashmau',
         # Pankration
         'The_Colosseum', 'The_Sanctuary_of_ZiTah')


def prepare(root, logs):
    # Production links module translation units into xi_map. Link them into the
    # CI-only executable as well so static registrars and Lua bindings are live.
    # The upstream simulation derives synthetic remote addresses from the character ID.
    # Let this test explicitly create a loopback peer through the same stock login/session path.
    # It also ticks only areas that list players themselves, which leaves instances frozen.
    subprocess.run(['git', 'apply', str(Path(__file__).with_name('test-harness.patch'))],
                   cwd=root, check=True)
    sources = sorted((root / 'modules').glob('handheld_*/cpp/*.cpp'))
    with (root / 'src/test/CMakeLists.txt').open('a') as cmake:
        cmake.write('\ntarget_sources(xi_test PRIVATE\n')
        for source in sources:
            cmake.write(f'    "${{CMAKE_SOURCE_DIR}}/{source.relative_to(root)}"\n')
        cmake.write(')\n')
    with (logs / 'solo-test-build.log').open('w') as output:
        subprocess.run(['cmake', '--build', 'build', '--parallel', '2', '--target', 'xi_test'],
                       cwd=root, stdout=output, stderr=subprocess.STDOUT, check=True, timeout=2400)
    # Source archives omit gitlinks. Fetch just the pinned zones exercised here.
    for kind, ext in [('navmeshes', '.nav'), ('ximeshes', '.ximesh')]:
        directory = root / kind
        directory.mkdir(exist_ok=True)
        revision = COMPATIBILITY[0]['pins'][kind]
        for zone in ZONES:
            path = directory / (zone + ext)
            url = f'https://raw.githubusercontent.com/{REPOSITORIES[kind]}/{revision}/{path.name}'
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(url, timeout=120) as response, path.open('wb') as output:
                        shutil.copyfileobj(response, output)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)


def run(root, logs, env):
    expected = {}
    for source, destination in FIXTURES.items():
        fixture = Path(__file__).parent / source
        shutil.copyfile(fixture, root / 'scripts/tests' / destination)
        name = Path(destination).name
        expected[name] = GENERATED.get(name) or len(re.findall(r"^\s*it\(['\"]", fixture.read_text(), re.M))
    # Other specs move the simulated wall clock by days. The two processes that
    # compare saved dates run first, on the real clock and over the same database.
    schedules = {name: expected[name] for name in ('handheld_solo_nms.lua', 'handheld_solo_nms_schedule.lua')}
    first = _run_engine(root, logs, env, 'handheld_solo_nms', 'solo-nm-first', schedules)
    again = _run_engine(root, logs, dict(env, HH_NM_RESTART_PROBE='1'), 'handheld_solo_nms', 'solo-nm-reopen', schedules)
    return {
        'nm_first': first, 'nm_restart': again,
        'gameplay': _run_engine(root, logs, env, 'handheld_', 'solo-gameplay', expected),
    }


def _run_engine(root, logs, env, pattern, name, expected):
    report = logs / (name + '.json')
    report.unlink(missing_ok=True)
    with (logs / (name + '.log')).open('w') as output:
        finished = subprocess.run([str(root / 'xi_test'), '--file', pattern, '--keep-going', '--verbose',
                                   '--output', str(report)], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=output, stderr=subprocess.STDOUT, timeout=600)
    results = json.loads(report.read_text())['results'] if report.is_file() else dict(tests=[])
    failures = [test for test in results['tests'] if test['status'] != 'passed']
    for test in failures:
        print(f"FAILED {Path(test['filePath']).name}: {test['name']}\n{test.get('message') or test.get('trace') or ''}"[:2000], flush=True)
    if finished.returncode:
        raise AssertionError(f'{report.stem} ended with {finished.returncode} and {len(failures)} failed tests. See {name}.log')
    for name, count in expected.items():
        cases = [test for test in results['tests'] if Path(test['filePath']).name == name]
        if not count or len(cases) != count or any(test['status'] != 'passed' for test in cases):
            raise AssertionError(f'Incomplete native gameplay results for {name}: {cases}')
    summary = results['summary']
    print(f"Native gameplay, {report.stem}: {summary['passed']} of {summary['tests']} tests passed", flush=True)
    return summary
