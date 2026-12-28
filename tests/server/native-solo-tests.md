# Native Solo World acceptance tests

Everything here runs on throwaway data. CI does all of it on ARM64 in `.github/workflows/server-source.yml`, through `source-build-check.sh`.

| Script | What it proves |
|---|---|
| `solo_native_gameplay.py` | Copies every `solo_*_integration.lua` into the pinned server's own test engine and checks each result. `FIXTURES` lists the files, `ZONES` the maps they need, and `test-harness.patch` the small changes to the engine. |
| `solo_payload_chain.py` | Every way to install the payload ends the same: the untouched pin, exports of 0.8.8 and 0.8.6, step by step, Windows line endings. Edited files are refused, and the preview says so before. |
| `solo_upgrade_rehearsal.py` | A populated 0.8.8 world is played, upgraded, rolled back, restored, exported, imported, switched to the standard server and back, with the real tools of both releases and no network. |
| `solo_test_world.py` | Writes the ready-made world with prepared characters and signs in as each of them. |
| `startup_benchmark.py` | Times cold and warm starts for the startup choices. |

To run one area by hand, use a checkout of the pinned server with the solo payload installed and its SQL in a disposable database. `prepare()` in `solo_native_gameplay.py` applies the engine patch, links every `modules/handheld_*/cpp/*.cpp` into `xi_test` and fetches the maps. Then:

```sh
cmake --build build --target xi_test
./xi_test --file 'handheld_' --keep-going --verbose
HH_NM_RESTART_PROBE=1 ./xi_test --file handheld_solo_nms --keep-going --verbose
```

Never run two of these engines on one database. They give their characters the same numbers.

The gameplay cases cover the normal client command and release packets, companion combat and persistence, all 20 job templates, a claimed casket in Ghelsba Outpost, logging, crafting skill progression and a fishing cast and release.

The CHARREQ case sends the client requests used by party cutscenes. It checks the map's spawn replies for a Trust, a summoned avatar, an NPC and another player. It also checks the extra status response for the requesting player and the existing filters for ordinary monsters, hidden GMs and missing actor IDs. The test ends at the map's outgoing packet queue. Rendering and completion of a victory cutscene require a game client.

The native source qualification also runs the Android menu file exchange. It compiles the app's `SquadMenuClient.java` with Android's JSON library and runs it alongside `xi_test`. Two simulated map sessions exercise a local login and a remote login. The test checks the summoned party member, removal after dismissal, a fresh menu after zoning, and the outcomes of expired or repeated requests. The source qualification writes the result to `logs/solo-menu-wire.json` and the JVM output to `logs/solo-menu-android.log`.
