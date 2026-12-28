"""One bounded, monotonic summary of the latest managed server start.

Every number here is observed by the supervisor. Map stages come from the log
lines xi_map prints, so each stage time is accurate to one supervisor poll.
"""
import json
import os
from pathlib import Path
import time

MAX_STAGES = 48


class StartupTiming:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.started = self.mark = clock()
        self.steps = []
        self.ready = {}
        self.map_stages = []
        self.notes = {}

    def elapsed(self):
        return round(self.clock() - self.started, 3)

    def step(self, name):
        """Close the step that just finished."""
        now = self.clock()
        self.steps.append(dict(name=name, seconds=round(now - self.mark, 3)))
        self.mark = now

    def process_ready(self, names):
        for name in names:
            self.ready.setdefault(name, self.elapsed())

    def map_stage(self, stage):
        if stage and len(self.map_stages) < MAX_STAGES and (not self.map_stages or self.map_stages[-1]["stage"] != stage):
            self.map_stages.append(dict(stage=stage, at=self.elapsed()))

    def note(self, **fields):
        self.notes.update(fields)

    def summary(self, outcome):
        return dict(format=1, outcome=outcome, total_seconds=self.elapsed(), steps=self.steps,
                    process_ready_seconds=self.ready, map_stages=self.map_stages, observed="supervisor clock", **self.notes)


def peak_memory(pid):
    """Peak resident memory of one server process in KiB, where the kernel reports it."""
    try:
        for line in Path(f"/proc/{int(pid)}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def publish(path, summary):
    """Keep the latest start and the nine before it, without growing a log."""
    path = Path(path)
    history = []
    try:
        if path.is_file() and path.stat().st_size < 1024 * 1024:
            history = json.loads(path.read_text()).get("starts", [])
    except (OSError, ValueError, AttributeError):
        history = []
    pending = path.with_name(path.name + ".new")
    pending.write_text(json.dumps(dict(format=1, starts=([summary] + history)[:10]), indent=1))
    os.replace(pending, path)
