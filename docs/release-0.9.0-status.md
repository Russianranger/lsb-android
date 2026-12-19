# LSB Android 0.9.0 — release status

Working record for the one-release roadmap. Update it with every milestone so the work can resume after a context reset.

## Handoff block

```text
Branch / HEAD / uncommitted work: feature/one-release-0.9.0, based on d6f26a1 (0.8.8). A–G are written. See git log.
Last green test and evidence link: all 128 native tests, both NM restart runs and 198 server unit tests in the workspace
A–H status with outstanding subfeatures: see the matrix
Migrations applied to disposable data and rollback result: 0001 to 0003 on fixtures, rehearsal of the full chain pending
Next failing test or concrete action: push, watch CI, then H (validation, packaging, handoff)
Device-only checks and unresolved owner decisions: original signing key is not available in this workspace
```

## Baseline (before any change)

| Check | Result |
|---|---|
| Branch tip of PR #12 | `d6f26a14483adbe84f03b32c945eacce3419b97f`, unchanged from the brief. #9, #10, #11 and #12 are linear ancestors. |
| `python3 scripts/test.py` | Passed (JDK 17) |
| `tests/server` unit tests | 182 passed |
| `tests/runtime` unit tests | 202 passed |
| `scripts/test-android.py` and APK build | Needs Maven Central and the Android SDK, which this workspace cannot reach. Run in GitHub Actions. |
| Highest published version code | 92 (0.8.8). 93 is free. |

## Matrix

States: **done** = implemented and verified here · **device** = implemented, awaiting device confirmation · **pin** = already satisfied on the pin · **blocked** = with evidence · **open** = not finished

| Item | State | Files | Migration | Evidence | Outstanding |
|---|---|---|---|---|---|
| A1 format 7, staged migrations, preview | open | | | | |
| A1 deployed-format gating | open | | | | |
| A2 granular capabilities and typed protocol | open | | | | |
| A2 Solo rules settings | open | | | | |
| B1 battlefield lifetime | open | | | Confirmed by reading the pin: a player's pet and Trusts keep `PBattlefield` after the player leaves | |
| B1 database shutdown | open | | | | |
| B2 guild opening stock | open | | | | |
| B2 venture XP and limit breaks | open | | | | |
| B2 persistent Signet | open | | | | |
| B2 Castle Oztroja torches | open | | | | |
| B3 quest waits | open | | | | |
| C1 five presets | open | | | | |
| C2 behaviour, one-shot requests, gear sets | open | | | | |
| C3 rules editor | open | | | | |
| D1 guilds dashboard | open | | | | |
| D2 containers and item moves | open | | | | |
| D3 map floors | open | | | | |
| E1 NM schedules, multiplier, land kings | open | | | | |
| E2 weapon effects | open | | | | |
| E3 auction supply and HQ/NQ guard | open | | | | |
| F restricted battlefields | open | | | | |
| G Pankration | open | | | | |
| H1 startup timing | open | | | | |
| H2 incremental evidence | open | | | | |
| H3 validation | open | | | | |
| H4 packaging and signing | open | | | | Original key needed for an install-over APK |

## Development workspace notes

- Pinned sources used as references: LandSandBoat/server `6d5a513`, Hurami89/xi-forever-offline-server `0effd89`, Hurami89/xi-forever-offline `4621d9c`.
- Native tests run `xi_test` in an Ubuntu 26.04 container with GCC 15, the same toolchain the handheld uses. ARM64 evidence comes from GitHub Actions.
