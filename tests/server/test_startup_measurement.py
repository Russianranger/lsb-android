"""Startup summaries, optional read-ahead and the switches that select them."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'server'))
import manager
import read_ahead
import startup_timing


class TimingTests(unittest.TestCase):
    def test_steps_add_up_on_the_monotonic_clock(self):
        ticks = iter([100.0, 102.5, 103.0, 110.25, 111.0, 120.0])
        timing = startup_timing.StartupTiming(clock=lambda: next(ticks))
        timing.step('Check server programs')
        timing.step('Check map files')
        timing.process_ready(['xi_connect'])
        timing.map_stage('Loading zones')
        timing.note(experiments=dict(read_ahead=0))
        summary = timing.summary('ready')
        self.assertEqual([(step['name'], step['seconds']) for step in summary['steps']], [('Check server programs', 2.5), ('Check map files', 0.5)])
        self.assertEqual(summary['process_ready_seconds'], {'xi_connect': 10.25})
        self.assertEqual(summary['map_stages'], [dict(stage='Loading zones', at=11.0)])
        self.assertEqual((summary['total_seconds'], summary['outcome'], summary['experiments']), (20.0, 'ready', dict(read_ahead=0)))

    def test_repeated_stages_and_log_floods_stay_bounded(self):
        timing = startup_timing.StartupTiming()
        for number in range(500):
            timing.map_stage('stage ' + str(number // 2))
        self.assertEqual(len(timing.map_stages), startup_timing.MAX_STAGES)
        self.assertEqual(timing.map_stages[1]['stage'], 'stage 1')

    def test_the_latest_ten_starts_are_kept_and_damage_is_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'startup-timing.json'
            for number in range(13):
                startup_timing.publish(path, dict(number=number))
            self.assertEqual([item['number'] for item in json.loads(path.read_text())['starts']], list(range(12, 2, -1)))
            for damage in ('{', '[]', 'null', ''):
                path.write_text(damage)
                startup_timing.publish(path, dict(number=1))
                self.assertEqual(json.loads(path.read_text()), dict(format=1, starts=[dict(number=1)]))
            self.assertEqual([item.name for item in Path(folder).iterdir()], ['startup-timing.json'])

    def test_peak_memory_is_read_from_the_kernel_or_absent(self):
        self.assertGreater(startup_timing.peak_memory(os.getpid()), 1000)
        self.assertIsNone(startup_timing.peak_memory(2 ** 30))


class ReadAheadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'server'
        for name, size in (('scripts/globals/a.lua', 10), ('data/zone.yml', 20), ('navmeshes/1.nav', 5000), ('ximeshes/2.ximesh', 300)):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x' * size)
        (self.root / 'conf').mkdir()
        (self.root / 'conf/secret.txt').write_text('not a game file')

    def run_to_end(self, workers, **options):
        opened = []
        real = os.open
        with mock.patch.object(read_ahead.os, 'open', side_effect=lambda path, *flags: opened.append(os.path.relpath(path, self.root)) or real(path, *flags)):
            warm = read_ahead.ReadAhead(self.root, workers, **options).start()
            for thread in warm._threads:
                thread.join(timeout=10)
            return opened, warm.stop()

    def test_off_starts_nothing(self):
        for workers in (0, 1, 3, 8):
            opened, result = self.run_to_end(workers)
            self.assertEqual((opened, result['workers'], result['requested_bytes']), ([], 0, 0))

    def test_two_and_four_workers_request_every_game_file_once(self):
        for workers in (2, 4):
            opened, result = self.run_to_end(workers)
            self.assertEqual(sorted(opened), ['data/zone.yml', 'navmeshes/1.nav', 'scripts/globals/a.lua', 'ximeshes/2.ximesh'])
            self.assertEqual(result, dict(workers=workers, requested_bytes=5330, files=4, finished=True))

    def test_bytes_are_limited_and_links_are_not_followed(self):
        outside = self.root.parent / 'outside.nav'
        outside.write_bytes(b'y' * 100)
        (self.root / 'navmeshes/0.nav').symlink_to(outside)
        _, result = self.run_to_end(2)
        self.assertEqual((result['requested_bytes'], result['files']), (5330, 4))
        _, result = self.run_to_end(2, limit=25)
        self.assertLessEqual(result['requested_bytes'], 25 + 5000)
        self.assertLess(result['files'], 4)

    def test_stop_ends_the_workers_early(self):
        started, proceed = threading.Event(), threading.Event()
        real = os.open

        def slow(path, *flags):
            started.set()
            proceed.wait(5)
            return real(path, *flags)
        with mock.patch.object(read_ahead.os, 'open', side_effect=slow):
            warm = read_ahead.ReadAhead(self.root, 2).start()
            self.assertTrue(started.wait(5))
            warm._stop.set()
            proceed.set()
            for thread in warm._threads:
                thread.join(timeout=5)
                self.assertFalse(thread.is_alive())
        self.assertLessEqual(warm.files, 2)


class SwitchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        patch = mock.patch.object(manager, 'STATE', self.state)
        patch.start()
        self.addCleanup(patch.stop)
        self.generation = self.state / 'generations/current-world'
        self.generation.mkdir(parents=True)

    def choose(self, generation='current-world', **values):
        (self.state / 'solo-rules.json').write_text(json.dumps(dict(generation=generation, values=values)))
        return manager.startup_experiments(self.generation)

    def test_trials_are_off_until_this_world_turns_them_on(self):
        off = dict(mesh_receipt=0, read_ahead=0)
        self.assertEqual(manager.startup_experiments(self.generation), off)
        self.assertEqual(self.choose(mesh_receipt=1, read_ahead=4), dict(mesh_receipt=1, read_ahead=4))
        self.assertEqual(self.choose(generation='another-world', mesh_receipt=1, read_ahead=4), off)
        self.assertEqual(self.choose(mesh_receipt=7, read_ahead=3), off)
        (self.state / 'solo-rules.json').write_text('{')
        self.assertEqual(manager.startup_experiments(self.generation), off)

    def test_records_of_deleted_worlds_are_removed(self):
        server = self.generation / 'server'
        server.mkdir()
        (server / '.gitmodules').write_text('')
        records = self.state / 'mesh-receipts'
        records.mkdir()
        for name in ('current-world.json', 'deleted-world.json', 'deleted-world.json.new'):
            (records / name).write_text('{}')
        manager.prepare_meshes(server, {}, receipt=records / 'current-world.json')
        self.assertEqual([path.name for path in records.iterdir()], ['current-world.json'])


if __name__ == '__main__':
    unittest.main()
