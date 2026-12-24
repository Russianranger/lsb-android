# LSB Android 0.9.0 — release status

Working record for the one-release roadmap. Update it with every milestone so the work can resume after a context reset.

## Handoff block

```text
Branch / HEAD / uncommitted work: feature/one-release-0.9.0, based on d6f26a1 (0.8.8). See git log.
Last green test and evidence link: https://github.com/Russianranger/lsb-android/actions/runs/50452451949 (server), see Evidence
A–H status with outstanding subfeatures: see the matrix
Migrations applied to disposable data and rollback result: 0001 to 0003, with a failed and a killed attempt, rollback and return (tests/server/solo_upgrade_rehearsal.py)
Next failing test or concrete action: none failing. Next: original signature, then the Thor route in TESTING-0.9.0.md
Device-only checks and unresolved owner decisions: original signing key; Thor and Odin measurements
```

## Matrix

**done** = implemented and verified off the device · **device** = implemented, awaiting confirmation on the handheld · **pin** = already right on the pinned server · **blocked** = cannot be finished here, with the reason

Native = the pinned map engine plays it through its own NPCs, packets and scripts (`tests/server/solo_*_integration.lua`). Wire = the real Android file client talks to a real map server (`SquadMenuWire.java`). Robolectric = the app's own screens on Android 13, and the changed ones again on Android 15.

| Item | State | Main files | Migration | Evidence | Outstanding |
|---|---|---|---|---|---|
| A1 format 7, ledger, staged upgrade | done | `solo_world/__init__.py`, `migrations.py`, `previous_files.json` | 0001 squad, 0002 plans, 0003 Pankration | `test_solo_world_payload.py`, `solo_payload_chain.py` (pin, 0.8.8, 0.8.6, step by step, CRLF, edited), `solo_upgrade_rehearsal.py` | |
| A1 older worlds under the new launcher | done | `manager.py` | none | Rehearsal plays a 0.8.8 world with both launchers. Solo off and on again keeps all data. | |
| A1 preview | done | `update_preview.py` | none | Preview and installer agree for every source in the chain, real build in CI | |
| A2 capabilities and typed requests | done | `handheld_menu.cpp`, `SquadMenuClient.java` | none | Wire, Robolectric with old capabilities | |
| A2 Settings → Solo rules | device | `SoloRulesEditor.java`, `rules.py`, `rules.json` | values in `server_variables` | `test_solo_world_payload.py`, Robolectric, native rule tests | Look and focus on the Thor |
| B1 battlefield lifetime | done | patch `0010` | none | Native: leave, warp, win, loss, time, KO, pet death, re-entry, two at once. Without the patch the pin fails three of these four tests, because a pet or Trust still points to its battlefield after the owner has left. With it all pass, and memcheck is clean. The reported crash itself did not occur in the tests. | Qu'Bia Arena exit with a pet on the Thor |
| B1 database shutdown | done | `manager.py` `OwnedDatabase`, `ServerRuntime`, `ServerService` | none | `test_database_shutdown.py`, ARM64 deployment job, rehearsal | |
| B1 immediate restart | done | `manager.py` `ensure_ports` | none | Found by the rehearsal: finished connections blocked a restart for a minute, also in 0.8.8. `test_manager.py` | |
| B1 clean map exit | done | patch `0017` | none | Found by the Pankration tests: fighting monsters and an open menu broke the exit | |
| B2 guild opening stock | done | patch `0011` | none | Native, 3 tests | |
| B2 venture XP and limit breaks | done | `handheld_ventures.cpp`, `handheld_storage.cpp` | none | Native fixture: below, at and above the cap, old venture, repeated claim | |
| B2 lasting Signet | done | `signet.lua` | character variable | Native | |
| B2 Castle Oztroja torches | done | `oztroja.lua` | none | Native, from all four stands | |
| B3 quest waits | done | patch `0012`, `quest_waits.lua` | none | Native, 9 tests. [Inventory](quest-waits-0.9.0.md) | |
| B3 eight other quests of the list | pin | | | Already about a minute on the pin | |
| C1 five saved parties | device | `presets.lua`, `handheld_plans.cpp`, `CompanionParties.java`, `SquadmatesDialog.java` | 0002 | Native, Wire, Robolectric | Touch and controller on the Thor. Food is not included: the pin has no way for a Trust to own or eat it. |
| C2 behaviour, orders, outfits | device | `tactics.lua`, `outfits.lua`, `handheld_tactics.cpp` | 0002 | Native, Robolectric | Feel of distances in real corridors |
| C2 elemental choice | done | `tactics.lua` | none | Native: weakest element, absorbing enemies | |
| C3 rules | device | `tactics.lua`, `CompanionTactics.java` | 0002 | Native: priority, no MP, a spell above the level, cooldown, damaged row, explanation, deleted outfit, a target behind an obstacle, five mates across a zone line in mid-cast | Editor on the lower screen |
| D one screen | device | `CompanionWindow.java`, `RuntimeActivity.java` | none | Robolectric: every panel on the main screen, controller focus, a shortcut after closing, pause | Comfort with a controller |
| D1 guilds | device | `guilds.lua`, `CompanionGuilds.java` | none | Native: nine guilds, two contracts, three clocks | |
| D2 storage | device | `handheld_items.cpp`, `CompanionStorage.java` | none | Wire: stale stack, closed or full container, wrong wardrobe, worn piece, merge, split, repeated tap, signature kept | Real client after a relog |
| D3 map floors | device | `core/MapFloors.java`, `CompanionMap.java` | none | Unit tests on meshes with stairs, Robolectric | Reading size on the Thor |
| E1 saved monsters, shorter waits, land kings | done | `timed_nms.lua`, `beastmen_kings.lua`, `land_kings.lua` | `server_variables` | Native, with a second process on the same database | |
| E2 weapon effects | done | `weapon_effects.lua`, patch `0013` | `weapon_effects.sql` | Native: all 44 listed, hits by owner and mate. [List](weapon-effects-0.9.0.md) | Numbers are estimates where the list says so |
| E3 supply, era filter, HQ and NQ | done | `auction.py`, catalogue 3 | catalogue only | `test_solo_auction.py`, `test_solo_auction_quality.py` | |
| E3 crafting torques | pin | | | Rare/Ex from caskets on the pin. The provisioner must not sell them. | |
| F Assault, Nyzul, Salvage, Dynamis, ToAU, battlefields | done | patches `0015`, `0016`, `encounters.lua` | none | Native, one or more full runs per family and the failures. [Coverage](battle-coverage-0.9.0.md) | Arrapago and Silver Sea Remnants stay closed: the server has no usable script for them |
| G Pankration | device | `modules/handheld_pit` | 0003 | Native, 16 tests over the whole acceptance run, 55 trainers without script errors, memcheck clean. Nothing from the Pit can be sold. [Guide](pankration.md) | One match with the real client |
| H1 startup summary | done | `startup_timing.py`, support ZIP | none | `test_startup_measurement.py`, [Startup](startup-0.9.0.md) | |
| H1 trials: map checks, read-ahead | device | `meshes.py`, `read_ahead.py` | none | Off. Three cold and three warm starts per choice on a PC: no gain from reused checks, about 6% of a cold start from read-ahead. 0.9.0 starts as fast as 0.8.8. | Cold and warm starts on the Thor, heat, first zone |
| H1 Lua cache, deferred zones | done | | | Evaluated and not built: parsing is 2% of a start, and late zones would move the wait into play. | |
| H2 incremental build | done | `source_build_integration.py` | none | ARM64: 701 of 715 objects reused, 14 rebuilt, 4 new, only `xi_map` linked, 127 s with two workers and nothing cached. 0.8.6 to 0.8.8 still reuses 713. | Time on the Thor |
| H3 standard server | done | | | With solo features off, the prepared source is byte for byte the one that 0.8.8 builds. Built in full here, staged on the same world, deployed and played. All solo data is kept. | |
| H3 offline | device | | | Rehearsal starts every world with no network at all | Airplane mode on the Thor |
| H4 advanced scenarios | done | `solo_test_world.py` | | A ready-made world with six prepared characters. The map engine signs in as each and passes its entrance. Imported, started and rolled back through the launcher's own actions. | |
| H4 signed APK | blocked | `scripts/sign-apk.py`, `build.yml` | | The original key is not in this workspace or the repository. CI builds and tests the package with a throwaway key. `sign-apk.py` signs that same package, only with the original certificate. | Owner: the keystore from `LSB-Android-preview-signing.zip`, as the repository secret `LSB_ANDROID_KEYSTORE` (base64), or signing it on a PC |

## Evidence

| Check | Where | Result |
|---|---|---|
| Server on ARM64: real 0.8.6, 0.8.8 and 0.9.0 builds, native tests, payload chain, upgrade rehearsal | [Server source compilation 50452451949](https://github.com/Russianranger/lsb-android/actions/runs/50452451949) | Passed. 132 of 132 gameplay tests, 5 of 5 before and after a restart. A populated 0.8.8 world was played, upgraded, rolled back, restored and played again with both real builds and no network. |
| Android 13: 244 tests, changed screens again on Android 15: 61 tests, APK built and inspected. Client runtimes and Windows helper on their own jobs. | [Verify baseline 50457415306](https://github.com/Russianranger/lsb-android/actions/runs/50457415306) | Passed, 305 of 305. The two client runtime jobs draw Direct3D in software and sometimes fail on GitHub's runners, usually by a timeout, as recorded in earlier releases too. One attempt for the commit before missed one half-transparent square in one frame and passed when repeated. Nothing they test has changed: their files are identical to 0.8.8. |
| Packaged files against 0.8.8 | CI payload lists of both builds | 89 of 104 files identical, among them every native library, the client runtime, the display bridge and the Windows helper. Changed: the manifest, the app code and 13 server files. Added: 44 server files. None removed. |
| The same native tests again and again | Workspace | 23 complete runs in a row without a failure, three of them on an overloaded processor. Repeating them found a healer that refused to cast on an owner behind an obstacle, now corrected. |
| Unit tests in the workspace | `scripts/test.py`, `tests/server` (228), `tests/runtime` (202) | Passed |
| Memory checks | Valgrind memcheck over all 132 native gameplay tests | No error in anything this project adds or changes. One in the pinned server's own code, also in 0.8.8: `CMobController::Move` reads 12 bytes in front of a path list that it has just emptied, seven times in the run. The value only decides whether a monster looks for a new path. Upstream has since corrected the line, so the next change of the pin brings the fix. |
| Original certificate | The published 0.8.4 APK | `f1e6b271…a035e`, checked with `apksigner`. `sign-apk.py` accepts only this one. |

## Eighteen saved slots (recorded, not enabled)

Six slots and five active mates stay. A larger roster would have to change:

- **Recall order.** `[HHSquad]Recall` joins one digit per slot in a 32-bit character variable. Two-digit slots need a table or a packed format, and old values must be read once.
- **Tables.** `slot` is a `TINYINT` without a check constraint, so the columns already fit. `handheld_squad_preset_mates` holds at most five rows per party and needs no change.
- **Limits in code.** `1..6` is checked in `squad.lua`, `ventures.lua`, `presets.lua`, `handheld_plans.cpp`, `handheld_storage.cpp`, `handheld_ventures.cpp`, `handheld_trust.cpp`, `CompanionSquad.java`, `CompanionParties.java` and `SquadmatesDialog.java`. An older launcher rejects a roster with a seventh slot, so this needs a new advertised capability.
- **Screens and messages.** The roster reply is built for six entries in 96 KiB and would need pages. `!squad call` takes one digit today.

## Baseline (before any change)

| Check | Result |
|---|---|
| Branch tip of PR #12 | `d6f26a14483adbe84f03b32c945eacce3419b97f`, unchanged from the brief. #9, #10, #11 and #12 are linear ancestors. |
| `python3 scripts/test.py` | Passed (JDK 17) |
| `tests/server` unit tests | 182 passed |
| `tests/runtime` unit tests | 202 passed |
| `scripts/test-android.py` and APK build | Needs Maven Central and the Android SDK, which this workspace cannot reach. Run in GitHub Actions. |
| Highest published version code | 92 (0.8.8). 93 is free. |

## Development workspace notes

- Pinned sources used as references: LandSandBoat/server `6d5a513`, Hurami89/xi-forever-offline-server `0effd89`, Hurami89/xi-forever-offline `4621d9c`. See [Sources](provenance-0.9.0.md).
- Native tests run `xi_test` in an Ubuntu 26.04 container with GCC 15, the same toolchain the handheld uses. ARM64 evidence comes from GitHub Actions.
- Never run two `xi_test` processes on one database. They hand out the same character numbers.
