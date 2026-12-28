"""World-specific solo rules, kept in the game database and edited from Settings.

A rule travels with its world through copies, checkpoints, backups and rollback
because it is an ordinary server variable. The stored number is value + 1, so a
missing row always means "use the default" (the map reads zero for both a missing
and a zero variable). The launcher writes the requested changes to one pending
file. The supervisor applies it here, on the world it was written for.
"""
import json
import os
from pathlib import Path
import time

PREFIX = "[HHRule]"
PENDING = "solo-rules-pending.json"
CURRENT = "solo-rules.json"
MAX_BYTES = 16384
CATALOGUE = {rule["id"]: rule for rule in json.loads(
    (Path(__file__).resolve().parent / "modules/handheld_solo/rules.json").read_text())["rules"]}


def allowed(rule):
    return (0, 1) if rule["type"] == "switch" else tuple(value for value, _ in rule["choices"])


def check(values):
    """Accept only known rules and their listed values."""
    if not isinstance(values, dict) or not values:
        raise ValueError("No solo rules were selected")
    for name, value in values.items():
        rule = CATALOGUE.get(name)
        if rule is None:
            raise ValueError("Unknown solo rule")
        if type(value) is not int or value not in allowed(rule):
            raise ValueError("Unsupported value for " + rule["title"])
    return values


def load(query):
    """Every rule with its saved value or default. Unknown saved values fall back."""
    values = {name: rule["default"] for name, rule in CATALOGUE.items()}
    names = ",".join(f"'{PREFIX}{name}'" for name in CATALOGUE)
    for line in query(f"SELECT name,value FROM server_variables WHERE name IN ({names});").splitlines():
        name, stored = line.split("\t")
        name, value = name[len(PREFIX):], int(stored) - 1
        if value in allowed(CATALOGUE[name]):
            values[name] = value
    return values


def save(query, values):
    rows = ",".join(f"('{PREFIX}{name}',{value + 1},0)" for name, value in check(values).items())
    query(f"INSERT INTO server_variables (name,value,expiry) VALUES {rows} "
          "ON DUPLICATE KEY UPDATE value=VALUES(value),expiry=0;")


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        return None
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class RuleStore:
    """Apply pending edits to the active world and publish what it now uses."""

    def __init__(self, query, state, generation, parent=None, notify=None):
        self.query = query
        self.state = Path(state)
        # An edit made while the server was stopped may be followed by deploying
        # a copy of that same world. It must never reach an unrelated rollback.
        self.generation = generation
        self.worlds = {generation, parent} - {None}
        self.notify = notify
        self.values = {}

    def _publish(self, message=""):
        path = self.state / CURRENT
        pending = path.with_name(path.name + ".new")
        pending.write_text(json.dumps(dict(format=1, generation=self.generation, values=self.values,
                                           applied_at=int(time.time()), message=message)))
        os.replace(pending, path)

    def start(self):
        self.values = load(self.query)
        self._apply(quiet=True)
        self._publish()
        return self.values

    def _apply(self, quiet=False):
        path = self.state / PENDING
        if not path.exists() and not path.is_symlink():
            return False
        request = _read(path)
        message = ""
        try:
            if request is None:
                raise ValueError("The saved rule changes could not be read")
            if request.get("generation") not in self.worlds:
                raise ValueError("Those rule changes were made for another saved world")
            save(self.query, request.get("values"))
            self.values = load(self.query)
        except ValueError as error:
            message = str(error)
            print("Solo rules not changed: " + message, flush=True)
        path.unlink(missing_ok=True)
        if not quiet:
            self._publish(message)
        return not message

    def service(self):
        if self._apply() and self.notify is not None:
            self.notify()
