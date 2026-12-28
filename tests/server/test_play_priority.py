"""Moving a loaded server off the game's cores."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'server'))
import manager
import play_priority

# Three small, four medium and one big core, as on the Thor.
THOR = {0: 325, 1: 325, 2: 325, 3: 870, 4: 870, 5: 910, 6: 910, 7: 1024}


class CoreChoiceTests(unittest.TestCase):
    def test_the_three_fastest_cores_stay_with_the_game(self):
        self.assertEqual(play_priority.server_cores(THOR), {0, 1, 2, 3, 4})

    def test_equal_unknown_or_few_cores_are_left_alone(self):
        for speed in (dict.fromkeys(range(8), 1024), None, {}, {0: 325, 1: 325, 2: 325, 3: 870, 4: 1024}):
            self.assertIsNone(play_priority.server_cores(speed))
        # Whatever the layout, the server keeps at least its minimum.
        self.assertEqual(play_priority.server_cores({0: 1, 1: 2, 2: 3, 3: 4, 4: 5, 5: 6}), {0, 1, 2})

    def test_speed_comes_from_the_kernel_with_a_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for cpu in (0, 1):
                (folder / f'cpu{cpu}/cpufreq').mkdir(parents=True)
                (folder / f'cpu{cpu}/cpufreq/cpuinfo_max_freq').write_text(f'{2000000 + cpu}\n')
            self.assertEqual(play_priority.speeds({0, 1}, folder), {0: 2000000, 1: 2000001})
            (folder / 'cpu0/cpu_capacity').write_text('300\n')  # incomplete, so not used
            self.assertEqual(play_priority.speeds({0, 1}, folder), {0: 2000000, 1: 2000001})
            (folder / 'cpu1/cpu_capacity').write_text('1024\n')
            self.assertEqual(play_priority.speeds({0, 1}, folder), {0: 300, 1: 1024})
            self.assertIsNone(play_priority.speeds({0, 1, 2}, folder))


    def test_cores_that_are_asleep_count_too(self):
        # As on the Thor: the kernel's answer to the system call leaves out sleeping cores, its status file does not.
        with mock.patch('os.sched_getaffinity', return_value={0, 1, 2, 3, 4, 6}), mock.patch.object(play_priority, 'speeds', return_value=THOR) as speeds:
            for text, expected in (('0-7', set(range(8))), ('0-2,5\n', {0, 1, 2, 5}), ('3', {3}), ('', {0, 1, 2, 3, 4, 6}), ('x-y', {0, 1, 2, 3, 4, 6})):
                with mock.patch.object(play_priority, 'status', side_effect=lambda name: text if name == 'Cpus_allowed_list' else ''):
                    self.assertEqual(play_priority.allowed(), expected)
                    receipt = play_priority.apply([])
                    speeds.assert_called_with(expected, play_priority.CPUS)
                    if len(expected) == 8:
                        self.assertEqual((receipt['server_cores'], receipt['game_cores']), ([0, 1, 2, 3, 4], [5, 6, 7]))
        self.assertEqual(play_priority.allowed(), os.sched_getaffinity(0), 'no core sleeps here')
        self.assertEqual(play_priority.status('Cpus_allowed_list', Path('/nowhere')), '')


class RealProcessTests(unittest.TestCase):
    def setUp(self):
        program = 'import threading,time\nfor _ in range(3):threading.Thread(target=time.sleep,args=(30,),daemon=True).start()\nprint("up",flush=True);time.sleep(30)'
        self.process = subprocess.Popen([sys.executable, '-c', program], stdout=subprocess.PIPE)
        self.addCleanup(self.process.stdout.close)
        self.addCleanup(self.process.wait)
        self.addCleanup(self.process.kill)
        self.process.stdout.readline()

    def test_every_thread_is_moved_and_new_ones_inherit(self):
        allowed = sorted(os.sched_getaffinity(0))
        slow = set(allowed[:-1]) or set(allowed)
        with mock.patch.object(play_priority, 'server_cores', return_value=slow):
            receipt = play_priority.apply([self.process.pid])
        found = play_priority.threads(self.process.pid)
        self.assertEqual((len(found), receipt['threads'], receipt['failed']), (4, 4, 0))
        for thread in found:
            self.assertEqual(os.getpriority(os.PRIO_PROCESS, thread), play_priority.NICE)
            self.assertEqual(os.sched_getaffinity(thread), slow)
        self.assertEqual(receipt['server_cores'], sorted(slow))
        self.assertEqual(os.getpriority(os.PRIO_PROCESS, 0), 0, 'the manager itself stays responsive')

    def test_the_servers_own_proot_moves_along(self):
        self.assertEqual(play_priority.tracer(), 0)
        with mock.patch.object(play_priority, 'tracer', return_value=self.process.pid):
            self.assertEqual(play_priority.apply([])['threads'], 4)
        self.assertEqual(os.getpriority(os.PRIO_PROCESS, self.process.pid), play_priority.NICE)

    def test_a_finished_process_and_a_refused_change_do_not_raise(self):
        self.assertEqual(play_priority.apply([2 ** 30])['threads'], 0)
        with mock.patch('os.setpriority', side_effect=PermissionError):
            self.assertEqual(play_priority.apply([self.process.pid])['failed'], 4)


class ManagerTests(unittest.TestCase):
    def test_the_switch_and_any_failure_leave_the_server_running(self):
        running, gone = mock.Mock(pid=11, **{'poll.return_value': None}), mock.Mock(pid=12, **{'poll.return_value': 0})
        with mock.patch.object(manager, 'children', [running, gone]), mock.patch.object(play_priority, 'apply', return_value={'threads': 3}) as apply:
            self.assertEqual(manager.yield_to_game(False), {'requested': False})
            apply.assert_not_called()
            self.assertEqual(manager.yield_to_game(True), {'threads': 3})
            apply.assert_called_once_with([11])
            apply.side_effect = PermissionError
            self.assertEqual(manager.yield_to_game(True), {'requested': True, 'error': 'PermissionError'})

    def test_only_an_explicit_off_turns_it_off(self):
        for request, expected in (({}, True), ({'game_first': True}, True), ({'game_first': False}, False)):
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(manager, 'serve') as serve:
                folder = Path(folder)
                with mock.patch.multiple(manager, STATE=folder, RUN=folder, LOGS=folder), mock.patch('signal.signal'):
                    (folder / 'request.json').write_text(__import__('json').dumps(dict(request, action='start')))
                    manager.main()
                serve.assert_called_once_with(expected)


if __name__ == '__main__':
    unittest.main()
