"""The supervisor's database lifetime: orderly close, slow flush, refusal and recovery."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'server'))
import manager as m

# Stands in for mariadbd: closes on SIGTERM after a delay, and proves it finished.
FAKE = """
import signal, sys, time, pathlib
root = pathlib.Path(sys.argv[1]); delay = float(sys.argv[2]); code = int(sys.argv[3])
def stop(*_):
    if delay < 0: return
    time.sleep(delay); (root / 'flushed').write_text('complete'); sys.exit(code)
signal.signal(signal.SIGTERM, stop)
(root / 'open').touch()
while True: time.sleep(.05)
"""


class DatabaseShutdownTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='lsb-db-stop-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.generation = self.root / 'generation'
        self.generation.mkdir()
        for name in ('run', 'logs'):
            (self.root / name).mkdir()
        self.statuses = []
        self.enterContext(mock.patch.multiple(m, RUN=self.root / 'run', LOGS=self.root / 'logs', children=[], database=None))
        self.enterContext(mock.patch.object(m, 'status', side_effect=lambda phase, message, **f: self.statuses.append(phase)))
        self.addCleanup(self.reap)

    def reap(self):
        for process in getattr(self, 'processes', []):
            if process.poll() is None:
                process.kill()
            process.wait()

    def open(self, delay=0.0, code=0, ready=True):
        process = subprocess.Popen([sys.executable, '-c', FAKE, str(self.root), str(delay), str(code)], start_new_session=True)
        self.processes = getattr(self, 'processes', []) + [process]
        deadline = time.monotonic() + 10
        while not (self.root / 'open').exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.01)
        m.children.append(process)
        m.database = m.OwnedDatabase(process, self.generation)
        m.database.ready = ready
        return process

    def marker(self):
        return (self.generation / 'database-open.json').exists()

    def test_waits_for_the_owned_process_not_for_the_admin_client(self):
        process = self.open(delay=2.5)
        admin = subprocess.CompletedProcess([], 0)

        def accepted(args, **kwargs):
            self.assertEqual(args[0], 'mariadb-admin')
            os.kill(process.pid, signal.SIGTERM)  # The server has only started to flush.
            return admin
        with mock.patch.object(m.subprocess, 'run', side_effect=accepted):
            m.stop_database({'root': 'secret'})
        self.assertEqual(process.returncode, 0)
        self.assertTrue((self.root / 'flushed').exists())
        self.assertFalse(self.marker())
        self.assertIn('closing_database', self.statuses)
        self.assertIsNone(m.database)

    def test_client_timeout_or_refusal_still_closes_the_server_in_order(self):
        for outcome in (subprocess.TimeoutExpired('mariadb-admin', 30), subprocess.CompletedProcess([], 1), OSError('No space left')):
            with self.subTest(outcome=type(outcome).__name__):
                (self.root / 'open').unlink(missing_ok=True)
                process = self.open(delay=.1)

                def run(args, **kwargs):
                    if isinstance(outcome, subprocess.TimeoutExpired):
                        os.kill(process.pid, signal.SIGTERM)
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome
                with mock.patch.object(m.subprocess, 'run', side_effect=run):
                    m.stop_database({'root': 'secret'})
                self.assertEqual(process.returncode, 0)
                self.assertFalse(self.marker())

    def test_full_disk_cannot_stop_the_shutdown(self):
        process = self.open(delay=2.2)
        with mock.patch.object(m, 'cnf', side_effect=OSError('No space left')), \
                mock.patch.object(m, 'status', side_effect=OSError('No space left')):
            m.stop_database({'root': 'secret'})
        self.assertEqual(process.returncode, 0)

    def test_bounded_failure_keeps_the_recovery_marker_and_names_the_next_step(self):
        process = self.open(delay=-1)
        with mock.patch.object(m, 'DATABASE_STOP_SECONDS', .4), \
                mock.patch.object(m.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(RuntimeError, 'Start this world once before copying') as error:
                m.stop_database({'root': 'test-secret'})
        self.assertNotIn('test-secret', str(error.exception))
        self.assertEqual(process.returncode, -signal.SIGKILL)
        self.assertTrue(self.marker())

    def test_error_exit_is_never_reported_as_a_clean_close(self):
        self.open(code=3)
        with self.assertRaises(RuntimeError):
            m.stop_children()
        self.assertTrue(self.marker())

    def test_cancelled_before_the_first_connection_is_an_ordinary_stop(self):
        self.open(code=1, ready=False)
        m.stop_children()
        self.assertTrue(self.marker())

    def test_writers_stop_before_the_database_and_a_second_stop_is_harmless(self):
        order = []
        helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)
        self.processes = [helper]
        m.children.append(helper)
        process = self.open()
        real = m.close_database

        def close(creds=None):
            order.append(helper.poll() is not None and process.poll() is None)
            return real(creds)
        with mock.patch.object(m, 'close_database', side_effect=close):
            m.stop_children()
            m.stop_children()
        self.assertEqual(order, [True])
        self.assertEqual(m.children, [])

    def test_a_new_database_is_refused_while_the_previous_one_is_saving(self):
        self.open(delay=-1)
        with self.assertRaisesRegex(RuntimeError, 'still saving'):
            m.start_database(self.generation)


@unittest.skipUnless(shutil.which('mariadbd') and os.geteuid() == 0, 'MariaDB server as root')
class RealDatabaseShutdownTests(unittest.TestCase):
    def test_interrupted_session_recovers_then_closes_and_restarts_at_once(self):
        with tempfile.TemporaryDirectory(prefix='lsb-db-real-') as folder:
            root = Path(folder)
            generation = root / 'generation'
            for name in ('run', 'logs', 'generation'):
                (root / name).mkdir()
            with mock.patch.multiple(m, RUN=root / 'run', LOGS=root / 'logs', children=[], database=None):
                try:
                    creds = m.start_database(generation)
                    m.sql('CREATE DATABASE world; CREATE TABLE world.saved (id INT PRIMARY KEY) ENGINE=InnoDB; '
                          'INSERT INTO world.saved VALUES (1),(2);', creds['root'])
                    # Lost power: no supervisor code runs at all.
                    os.killpg(m.database.process.pid, signal.SIGKILL)
                    m.database.process.wait()
                    m.children.clear()
                    self.assertTrue((generation / 'database-open.json').exists())
                    creds = m.start_database(generation)
                    self.assertEqual(json.loads((root / 'run/status.json').read_text())['phase'], 'recovering_database')
                    self.assertEqual(m.sql('SELECT COUNT(*) FROM world.saved;', creds['root']).strip(), '2')
                    for value in (3, 4):
                        m.sql(f'INSERT INTO world.saved VALUES ({value});', creds['root'])
                        process = m.database.process
                        m.stop_database(creds)
                        self.assertEqual(process.returncode, 0)
                        self.assertFalse((generation / 'database-open.json').exists())
                        creds = m.start_database(generation)
                    self.assertEqual(m.sql('SELECT COUNT(*) FROM world.saved;', creds['root']).strip(), '4')
                finally:
                    m.stop_children()


if __name__ == '__main__':
    unittest.main()
