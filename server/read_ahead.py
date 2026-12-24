"""Optional page-cache warm-up while MariaDB starts. It never changes a result.

The kernel is asked to read each file. Nothing is copied into this process, and
a cancelled or failed request only means that xi_map reads the file itself.
"""
import os
from pathlib import Path
import threading

# xi_map reads these in this order. Navigation meshes dominate the byte count.
FOLDERS = ("scripts", "data", "navmeshes", "ximeshes")
MAX_BYTES = 1536 * 1024 * 1024
CHUNK = 4 * 1024 * 1024


class ReadAhead:
    def __init__(self, root, workers, limit=MAX_BYTES):
        self.root = Path(root)
        self.workers = workers
        self.limit = limit
        self.bytes = self.files = 0
        self.finished = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads = []

    def _entries(self):
        for folder in FOLDERS:
            base = self.root / folder
            if base.is_symlink() or not base.is_dir():
                continue
            for path, directories, names in os.walk(base, followlinks=False):
                directories.sort()
                for name in sorted(names):
                    yield os.path.join(path, name)

    def start(self):
        if self.workers not in (2, 4) or not hasattr(os, "posix_fadvise"):
            return self
        entries = self._entries()
        for number in range(self.workers):
            thread = threading.Thread(target=self._run, args=(entries,), name=f"read-ahead-{number}", daemon=True)
            self._threads.append(thread)
            thread.start()
        return self

    def _next(self, entries):
        with self._lock:
            if self._stop.is_set() or self.bytes >= self.limit:
                return None
            return next(entries, None)

    def _run(self, entries):
        while (path := self._next(entries)) is not None:
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            except OSError:
                continue
            try:
                size = os.fstat(descriptor).st_size
                for offset in range(0, size, CHUNK):
                    if self._stop.is_set():
                        break
                    with self._lock:
                        if self.bytes >= self.limit:
                            break
                        self.bytes += min(CHUNK, size - offset)
                    os.posix_fadvise(descriptor, offset, CHUNK, os.POSIX_FADV_WILLNEED)
                with self._lock:
                    self.files += 1
            except OSError:
                pass
            finally:
                os.close(descriptor)

    def stop(self):
        """Useful only until the map has opened its files."""
        if self._threads and not self._stop.is_set():
            self.finished = not any(thread.is_alive() for thread in self._threads)
            self._stop.set()
            for thread in self._threads:
                thread.join(timeout=2)
        return dict(workers=self.workers if self._threads else 0, requested_bytes=self.bytes,
                    files=self.files, finished=self.finished)
