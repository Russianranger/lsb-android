"""Build and operate the optional handheld world inside the managed LSB generation."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import settings

# The combined payload of patches, modules, settings and saved-world tables. The
# APK version, schema steps, auction catalogue and menu features are separate.
FORMAT = 7
PATCHES = ("0001-personal-squad.patch", "0002-auction-demand.patch",
           "0003-personal-squad-release.patch", "0004-battlefield-companions.patch",
           "0005-multiple-personal-mates.patch", "0006-short-quest-waits.patch",
           "0007-independent-guild-contracts.patch", "0008-squad-artifact-quests.patch",
           "0009-daily-guild-stock.patch", "0010-battlefield-companion-exit.patch",
           "0011-guild-opening-stock.patch", "0012-selective-quest-waits.patch",
           "0013-mate-weapon-effects.patch", "0014-mate-tactics.patch",
           "0015-monarch-linn-rewards.patch", "0016-mate-encounters.patch",
           "0017-clean-shutdown.patch", "0018-survive-sleep.patch")
MODULES = ("handheld_solo", "handheld_squad", "handheld_pit")
ASSETS = Path(__file__).resolve().parent
# An exported source can already contain the managed files of an earlier release.
# Only those exact contents are replaced. Anything else belongs to the player.
PREVIOUS_MODULE_FILES = json.loads((ASSETS / "previous_files.json").read_text())


def patch_paths(filename):
    """Files one managed patch reads or writes, relative to the server source."""
    paths = []
    for line in (ASSETS / "patches" / filename).read_text().splitlines():
        if line.startswith(("--- a/", "+++ b/")):
            path = Path(line[6:].split("\t")[0])
            if path not in paths:
                paths.append(path)
    return paths


def _git_apply(root, patch, *options):
    return subprocess.run(["git", "apply", "--whitespace=nowarn", *options, str(patch)],
                          cwd=root, capture_output=True).returncode == 0


def apply_patches(root, patch_checked=None):
    """Bring every patched file to the same final contents from a pristine source,
    an exported older release, or a tree that already has the complete chain.

    Later patches can change lines that an earlier one added, so an individual
    reverse check on the finished tree proves nothing. Unwind the managed patches
    found in a small copy, newest first, then apply the whole chain to that copy.
    The selected source is written only after every patch has matched.
    """
    paths = sorted({path for name in PATCHES for path in patch_paths(name)})
    with tempfile.TemporaryDirectory(prefix="lsb-solo-patches-") as work:
        shadow = Path(work) / "server"
        shadow.mkdir()
        for path in paths:
            if (root / path).is_file():
                (shadow / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(root / path, shadow / path)
        for filename in reversed(PATCHES):
            patch = ASSETS / "patches" / filename
            if _git_apply(shadow, patch, "--reverse", "--check"):
                _git_apply(shadow, patch, "--reverse")
        for filename in PATCHES:
            if not _git_apply(shadow, ASSETS / "patches" / filename):
                raise ValueError(f"{filename} does not match the selected source. Fetch the supported "
                                 "LandSandBoat revision 6d5a5137024e21602e37032f6e55a682971329be and build again.")
            if patch_checked is not None:
                patch_checked(filename)
        for path in paths:
            source, target = shadow / path, root / path
            if not source.is_file():
                target.unlink(missing_ok=True)
            elif not target.is_file() or target.read_bytes() != source.read_bytes():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(source, target)


def install_modules(root):
    """Replace only files this launcher shipped. Custom files stop the build."""
    modules = root / "modules"
    retired = []
    for name in MODULES:
        source, target = ASSETS / "modules" / name, modules / name
        for item in target.rglob("*") if target.exists() else ():
            if not item.is_file():
                continue
            original = source / item.relative_to(target)
            # A Git checkout may rewrite line endings. That alone is not a custom edit.
            installed = item.read_bytes().replace(b"\r\n", b"\n")
            if original.is_file() and installed == original.read_bytes():
                continue
            key = item.relative_to(modules).as_posix()
            if hashlib.sha256(installed).hexdigest() not in PREVIOUS_MODULE_FILES.get(key, ()):
                raise ValueError(f"Conflicting files in modules/{name}: {key}. Choose a clean source snapshot.")
            if not original.is_file():
                retired.append(item)
    for item in retired:
        item.unlink()
    for name in MODULES:
        shutil.copytree(ASSETS / "modules" / name, modules / name, dirs_exist_ok=True)


def install(root, patch_checked=None):
    """Install into the disposable build workspace, before xi_map's CMake configure."""
    root = Path(root)
    modules = root / "modules"
    init = modules / "init.txt"
    if not init.is_file() or not (modules / "module_utils.lua").is_file():
        raise ValueError("This server source does not support the handheld world modules.")
    apply_patches(root, patch_checked)
    install_modules(root)
    content = init.read_text()
    registered = {line.strip().rstrip("/") for line in content.splitlines() if not line.startswith("#")}
    missing = [name for name in MODULES if name not in registered]
    if missing:
        with init.open("a") as output:
            if content and not content.endswith("\n"):
                output.write("\n")
            output.write("\n".join(missing) + "\n")
    settings.apply(root)


def _has_table(query, name):
    return query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() "
                 f"AND TABLE_NAME='{name}';").strip() == "1"


def retire(query):
    """Return a solo world's database to the standard server.

    Only live services and changed server data are undone. Squads, presets, Pit
    progress, saved rules and finished sales stay for a later solo build.
    """
    from . import auction, conquest
    conquest.disable(query)
    auction.disable(query)
    if _has_table(query, "item_mods"):
        sql = (ASSETS / "modules/handheld_solo/sql/weapon_effects.sql").read_text()
        ids = sql[sql.index("IN (\n") + 4:sql.index(");")]
        query(f"""DELETE FROM item_mods WHERE modId=1181 AND itemId IN ({ids});
            INSERT IGNORE INTO item_mods (itemId,modId,value) SELECT itemid,1181,1 FROM item_basic
                WHERE itemid IN (16594,17551,17552,17774,19114);
            INSERT IGNORE INTO item_mods (itemId,modId,value) SELECT itemid,431,1 FROM item_basic
                WHERE itemid IN (18696,18762);""")


def prepare_schema(root, query):
    """Also works with older dumps restored onto an already-built solo generation."""
    from . import auction, migrations
    migrations.migrate(root, query)
    auction.prepare(query)
    # Item tables are server data that a later import can replace. Register the
    # weapon effects on every staged copy, not once in the life of a world.
    if _has_table(query, "item_mods"):
        query((Path(root) / "modules/handheld_solo/sql/weapon_effects.sql").read_text())
    # Detect incompatible player imports while still in the isolated staging generation.
    # These reads also cover restores from a backup created before the feature existed.
    tables = query("""SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()
          AND TABLE_NAME IN ('auction_house','auction_house_items','delivery_box','conquest_system')
          AND ENGINE='InnoDB';""").strip()
    triggers = query("""SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=DATABASE()
          AND EVENT_OBJECT_TABLE='auction_house'
          AND ((TRIGGER_NAME='auction_house_buy' AND EVENT_MANIPULATION='UPDATE')
          OR (TRIGGER_NAME='auction_house_list' AND EVENT_MANIPULATION='INSERT'));""").strip()
    regions = query("SELECT COUNT(*) FROM conquest_system WHERE region_id BETWEEN 0 AND 18;").strip()
    if (tables, triggers, regions) != ('4', '2', '19'):
        raise ValueError("Solo world needs the standard auction and delivery tables, payout triggers, "
                         "and all 19 conquest regions. Check the staged database import.")


class WorldSession:
    """Run the local market and the away clock on the existing server supervisor.

    An upgraded launcher can still start a world deployed by an earlier release.
    deployed is that world's solo format: newer services, tables and catalogue
    changes stay off until its own server has been rebuilt and staged.
    """
    def __init__(self, query, deployed=FORMAT, rules=None):
        from . import auction, conquest
        self.query = query
        self.conquest = conquest
        self.auction = auction
        self.session = None
        self.catalogue = auction.CATALOG_VERSION if deployed >= 7 else auction.LEGACY_CATALOG
        self.rules = rules if deployed >= 7 else None

    def _era(self):
        return self.rules.values.get("auction_era", 0) if self.rules is not None else 0

    def start(self):
        if self.rules is not None:
            self.rules.start()
        self.session = self.conquest.start(self.query)
        self.next_heartbeat = time.monotonic() + self.conquest.HEARTBEAT_SECONDS
        self.next_market = 0
        self.service()

    def service(self):
        now = time.monotonic()
        if self.rules is not None:
            try:
                self.rules.service()
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                print(f"Solo rule change postponed: {error}", flush=True)
        if now >= self.next_heartbeat:
            self.next_heartbeat = now + self.conquest.HEARTBEAT_SECONDS
            try:
                self.conquest.heartbeat(self.query, self.session)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                print(f"Solo conquest heartbeat postponed: {error}", flush=True)
        if now >= self.next_market:
            self.next_market = now + self.auction.INTERVAL_SECONDS
            try:
                self.auction.tick(self.query, self.catalogue, self._era())
            except (RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                # Existing stock and character data remain usable until a later retry.
                print(f"Solo auction refresh postponed: {error}", flush=True)

    def stop(self):
        if self.session is not None:
            self.conquest.stop(self.query, self.session)
