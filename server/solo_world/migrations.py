"""Ordered, resumable changes to the saved solo tables.

query(statement) runs one MariaDB CLI session. MariaDB commits each DDL
statement on its own, so a step can stop halfway through. Every step therefore
checks or repeats safely, and is recorded only after it has finished. Adding a
step later is enough to upgrade worlds created by any earlier release.
"""
import re
from pathlib import Path

LEDGER = "handheld_solo_schema"


def _run_file(name):
    def step(root, query):
        query((Path(root) / "modules" / name).read_text())
    return step


# Stable IDs. Never rename or reorder a step that has shipped.
STEPS = (
    ("0001-squad-base", _run_file("handheld_squad/sql/handheld_squad.sql")),
    ("0002-squad-plans", _run_file("handheld_squad/sql/handheld_squad_plans.sql")),
    ("0003-pankration", _run_file("handheld_pit/sql/handheld_pit.sql")),
)

# Columns and keys the deployed map server relies on. A partly created or
# unrelated table with the same name must stop the staged copy, never the world.
COLUMNS = {
    "handheld_squad_mates": "charid slot name main_job sub_job role",
    "handheld_squad_jobs": "charid slot job total_xp",
    "handheld_squad_gear": "charid slot job equip_slot itemid",
    "handheld_squad_ventures": "charid slot job task ready_at xp gil itemid quantity",
    "handheld_squad_presets": "charid preset name",
    "handheld_squad_preset_mates": "charid preset position slot main_job sub_job role use_gear use_rules",
    "handheld_squad_settings": "charid slot setting value",
    "handheld_squad_gear_sets": "charid slot job situation equip_slot itemid",
    "handheld_squad_rules": "charid slot job position enabled target cond1 arg1 cond2 arg2 action choice cooldown gear",
    "handheld_pit_matches": "id charid live state ladder cage trainer monster own_level foe_level outcome exp jettons "
                            "discipline temper aggression week booked_at started_at decided_at closed_at",
    "handheld_pit_records": "charid ladder beaten wins draws losses",
    "handheld_pit_weeks": "charid week matches points place",
    "handheld_pit_rewards": "charid source jettons title claimed_at",
    "handheld_pit_services": "charid name value",
}
KEYS = {
    "handheld_squad_mates": "charid,slot",
    "handheld_squad_presets": "charid,preset",
    "handheld_squad_preset_mates": "charid,preset,position",
    "handheld_squad_settings": "charid,slot,setting",
    "handheld_squad_gear_sets": "charid,slot,job,situation,equip_slot",
    "handheld_squad_rules": "charid,slot,job,position",
    "handheld_pit_matches": "id",
    "handheld_pit_records": "charid,ladder",
    "handheld_pit_weeks": "charid,week",
    "handheld_pit_rewards": "charid,source",
    "handheld_pit_services": "charid,name",
}


def applied(query):
    found = query(f"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() "
                  f"AND TABLE_NAME='{LEDGER}';").strip()
    return set(query(f"SELECT step FROM {LEDGER};").split()) if found == "1" else set()


def migrate(root, query):
    """Finish every outstanding step, then check the result. Safe to repeat."""
    query(f"CREATE TABLE IF NOT EXISTS {LEDGER} (step VARCHAR(40) NOT NULL PRIMARY KEY, "
          "applied_at BIGINT UNSIGNED NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;")
    done = applied(query)
    finished = []
    for name, step in STEPS:
        if name in done:
            continue
        step(root, query)
        query(f"INSERT IGNORE INTO {LEDGER} (step,applied_at) VALUES ('{name}',UNIX_TIMESTAMP());")
        finished.append(name)
    validate(query)
    return finished


def validate(query):
    names = ",".join(f"'{name}'" for name in COLUMNS)
    present = {}
    for line in query(f"SELECT c.TABLE_NAME,c.COLUMN_NAME,t.ENGINE FROM information_schema.COLUMNS c "
                      f"JOIN information_schema.TABLES t USING (TABLE_SCHEMA,TABLE_NAME) "
                      f"WHERE c.TABLE_SCHEMA=DATABASE() AND c.TABLE_NAME IN ({names});").splitlines():
        table, column, engine = line.split("\t")
        present.setdefault(table, (engine, set()))[1].add(column)
    for table, columns in COLUMNS.items():
        engine, found = present.get(table, (None, set()))
        missing = set(columns.split()) - found
        if engine != "InnoDB" or missing:
            detail = "is missing " + ", ".join(sorted(missing)) if found else "was not created"
            raise ValueError(f"The staged solo table {table} {detail if missing else 'must use InnoDB'}. "
                             "The active world was not changed. Prepare the database again.")
    keys = {}
    tables = ",".join(f"'{name}'" for name in KEYS)
    for line in query(f"SELECT TABLE_NAME,GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) FROM information_schema.STATISTICS "
                      f"WHERE TABLE_SCHEMA=DATABASE() AND INDEX_NAME='PRIMARY' AND TABLE_NAME IN ({tables}) "
                      f"GROUP BY TABLE_NAME;").splitlines():
        table, columns = line.split("\t")
        keys[table] = columns
    for table, expected in KEYS.items():
        if keys.get(table) != expected:
            raise ValueError(f"The staged solo table {table} has an unexpected primary key. "
                             "The active world was not changed. Prepare the database again.")


def saved_schema_ready(query):
    """Used at startup: does this world's database contain the format 7 tables?"""
    names = [name for name, _ in STEPS]
    if not all(re.fullmatch(r"[a-z0-9-]{1,40}", name) for name in names):
        raise ValueError("Invalid migration step name")
    return set(names).issubset(applied(query))
