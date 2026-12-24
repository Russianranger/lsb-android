#!/usr/bin/env python3
"""Write server/solo_world/modules/handheld_pit/species.txt from a LandSandBoat checkout.

  python3 scripts/generate-pit-species.py /path/to/server        (needs PyYAML)

A soul reflector stores only a monster template ID. The map server cannot look a
template up by that ID at run time, so this keeps the few values the Pit needs to
show it: model, size, hitbox and move list. Templates without a plain monster
model (people, automatons and scripted placeholders) are left out, and the Pit
refuses them before it takes a plate. The file is read line by line when a
monster is registered, so it costs no memory and no startup time.

The idea of this list comes from XI: Forever Offline's make_pool_data.py
(https://github.com/Hurami89/xi-forever-offline-server, GPL-3.0). Hitboxes are
kept in tenths of a yalm, as in the source files.
"""
import sys
from pathlib import Path

import yaml

TARGET = Path(__file__).resolve().parents[1] / "server/solo_world/modules/handheld_pit/species.txt"


def families(server):
    """Species name -> (family ID, ecosystem name)."""
    found = {}
    tree = yaml.safe_load((server / "data/ecosystems.yaml").read_text(encoding="utf-8"))["ecosystems"]
    for ecosystem, body in tree.items():
        for family in (body.get("families") or {}).values():
            for species in family.get("species") or {}:
                found[species] = (family["id"], ecosystem)
    return found


def main(server):
    known, rows = families(server), {}
    for path in sorted((server / "data/zones").glob("*/mobs.yaml")):
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        for template in (data.get("templates") or {}).values():
            render = (template.get("attributes") or {}).get("render") or {}
            look = render.get("look") or {}
            if look.get("type") != "standard" or not look.get("model") or not template.get("id"):
                continue
            species = template["species"]
            family, ecosystem = known[species]
            rows.setdefault(template["id"], (look["model"], render.get("model_size") or 0, render.get("hitbox") or 0,
                                             template.get("skill_list_id") or 0, family, ecosystem, species))
    lines = ["# pool model size hitbox/10 skills family ecosystem species. Written by scripts/generate-pit-species.py."]
    lines += [" ".join(map(str, (pool, *rows[pool]))) for pool in sorted(rows)]
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)} monsters -> {TARGET}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
