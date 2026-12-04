# Native Solo World acceptance tests

Use a disposable database and a checkout of the pinned LandSandBoat server with Solo World enabled, its SQL installed, and the matching navmesh and ximesh submodules checked out. The fixtures create temporary characters and advance the test server's clock.

From the server checkout, set `android_repo` to the absolute path of this Android repository. Copy the suites into the server's test directory.

```sh
cp "$android_repo/tests/server/solo_squad_world_integration.lua" scripts/tests/systems/handheld_squad_live.lua
cp "$android_repo/tests/server/solo_gathering_integration.lua" scripts/tests/systems/handheld_solo_gathering.lua
cp "$android_repo/tests/server/solo_nms_integration.lua" scripts/tests/systems/handheld_solo_nms.lua
cp "$android_repo/tests/server/solo_ventures_integration.lua" scripts/tests/systems/handheld_ventures.lua
cp "$android_repo/tests/server/solo_charreq_integration.lua" scripts/tests/packets/c2s/handheld_charreq.lua
```

Upstream CMake links registered C++ modules to `xi_map`. For this test checkout, append the following to `src/test/CMakeLists.txt` once to register the same modules in `xi_test`.

```cmake
target_sources(xi_test PRIVATE
    "${CMAKE_SOURCE_DIR}/modules/handheld_squad/cpp/handheld_menu.cpp"
    "${CMAKE_SOURCE_DIR}/modules/handheld_squad/cpp/handheld_storage.cpp"
    "${CMAKE_SOURCE_DIR}/modules/handheld_squad/cpp/handheld_trust.cpp"
    "${CMAKE_SOURCE_DIR}/modules/handheld_squad/cpp/handheld_ventures.cpp")
```

With the server's normal build directory and test database settings configured, run from the checkout root.

```sh
cmake --build build --target xi_test
./xi_test --file 'handheld_' --keep-going --verbose
HH_NM_RESTART_PROBE=1 ./xi_test --file handheld_solo_nms --keep-going --verbose
```

The gameplay cases cover the normal client command and release packets, companion combat and persistence, all 20 job templates, a claimed casket in Ghelsba Outpost, logging, crafting skill progression and a fishing cast and release.

The CHARREQ case sends the client requests used by party cutscenes. It checks the map's spawn replies for a Trust, a summoned avatar, an NPC and another player. It also checks the extra status response for the requesting player and the existing filters for ordinary monsters, hidden GMs and missing actor IDs. The test ends at the map's outgoing packet queue. Rendering and completion of a victory cutscene require a game client.

The native source qualification also runs the Android menu file exchange. It compiles the app's `SquadMenuClient.java` with Android's JSON library and runs it alongside `xi_test`. Two simulated map sessions exercise a local login and a remote login. The test checks the summoned party member, removal after dismissal, a fresh menu after zoning, and the outcomes of expired or repeated requests. The source qualification writes the result to `logs/solo-menu-wire.json` and the JVM output to `logs/solo-menu-android.log`.
