"""Requests to the script outside of this sandbox: start and stop the world, and run one long job at a time."""
import fcntl
import os
import time
import uuid

from . import store

RUN = store.LAUNCHER / 'run'


def send(*words):
    line = ' '.join(words)
    if '\n' in line:
        raise ValueError('One line only')
    descriptor = os.open(RUN / 'control', os.O_WRONLY | os.O_NONBLOCK)
    try:
        os.write(descriptor, (line + '\n').encode())
    finally:
        os.close(descriptor)


def ask(word, timeout=20):
    """Send a request that the host answers with one word."""
    answer = RUN / (word + '.answer')
    answer.unlink(missing_ok=True)
    send(word)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if answer.exists():
            return answer.read_text().strip()
        time.sleep(.05)
    return 'no answer'


def locked(path):
    """True while the program that holds this lock file is alive."""
    try:
        with open(path) as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return False
            except BlockingIOError:
                return True
    except OSError:
        return False


class Job:
    """One run of manager.py or supervisor.py in its own sandbox."""
    current = None

    def __init__(self, kind, request, secret=None):
        if Job.current is not None and Job.current.code() is None:
            raise RuntimeError('Wait for the current work to finish')
        self.kind, self.id, self.session = kind, uuid.uuid4().hex[:12], ''
        if kind == 'world':
            self.folder, self.status_file = store.WORLD / 'run', store.WORLD / 'run/status.json'
        else:
            self.folder, self.status_file = store.GAME / 'session', store.GAME / 'session/status.json'
            self.session = request['session_id']
        self.status_file.unlink(missing_ok=True)
        store.write(self.folder / 'request.json', request)
        Job.current = self
        send('job', self.id, kind, 'plain' if secret is None else 'secret')
        end = time.monotonic() + 20
        while not (RUN / f'job-{self.id}.started').exists():
            if time.monotonic() > end:
                raise RuntimeError('LSB’s other half does not answer. Close LSB and open it again.')
            time.sleep(.02)
        if secret is not None:
            self.hand_over(secret)

    def hand_over(self, secret):
        """The sign-in goes through a pipe and is never written to disk."""
        end = time.monotonic() + 20
        while True:
            try:
                descriptor = os.open(RUN / 'secret', os.O_WRONLY | os.O_NONBLOCK)
                break
            except OSError:   # nobody reads yet
                if time.monotonic() > end:
                    raise RuntimeError('The game did not start in time') from None
                time.sleep(.05)
        try:
            os.write(descriptor, secret)
        finally:
            os.close(descriptor)

    def code(self):
        try:
            return int((RUN / f'job-{self.id}.exit').read_text())
        except (OSError, ValueError):
            return None

    def status(self):
        status = store.read(self.status_file)
        return status if self.kind == 'world' or status.get('session_id', self.session) == self.session else {}

    def stop(self):
        (self.folder / 'stop').touch()

    def log(self, lines=12):
        try:
            return '\n'.join((store.LAUNCHER / f'logs/job-{self.kind}.log').read_text(errors='replace').splitlines()[-lines:])
        except OSError:
            return ''

    def wait(self, report, say=lambda status: (status.get('message', ''), None)):
        """Follow the job to its end. report() raises InterruptedError when the user stops it."""
        while (code := self.code()) is None:
            status = self.status()
            try:
                report(*say(status))
            except InterruptedError:
                self.stop()
                end = time.monotonic() + 60
                while self.code() is None and time.monotonic() < end:
                    time.sleep(.1)
                raise
            time.sleep(.15)
        status = self.status()
        if code or status.get('phase') in ('error', 'stopped'):
            raise RuntimeError(status.get('error') or status.get('message') or self.log(4) or f'The work ended with code {code}')
        return status
