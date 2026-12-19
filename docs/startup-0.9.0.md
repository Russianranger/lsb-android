# Starting the server (0.9.0)

Every managed start now writes one line to Server logs and one entry to `startup-timing.json` (the last ten, also in the support ZIP). All times come from one monotonic clock in the supervisor. Map stages are read from the map server's own log lines, so they are accurate to one supervisor poll (half a second). Nothing about the ready checks, required ports or the safe acceleration fallback has changed.

**These are PC numbers.** Two x86-64 cores, a virtual disk, Ubuntu 26.04, all 300 zones, 735 MB of map files. They compare versions and choices with each other. They do not predict a Thor, where a start took about 96 seconds in Beta 0.7.

| Version and choice | Cold, median (worst) of 3 | Warm, median (worst) of 3 |
|---|---|---|
| 0.8.8 | 21.4 s (22.1) | 19.6 s (20.0) |
| **0.9.0, as delivered** | 21.6 s (21.8) | 19.5 s (20.0) |
| 0.9.0, map checks reused | 21.8 s (22.5) | 19.5 s (19.7) |
| 0.9.0, read-ahead with 2 workers | 20.2 s (20.8) | 19.7 s (20.0) |
| 0.9.0, read-ahead with 4 workers | 20.4 s (20.5) | 20.0 s (20.0) |

Cold means that the file cache was emptied first. Stopping took 2 seconds each time. The map server's memory peaked at about 2.7 GB in every variant.

| Step of a cold 0.9.0 start | Median |
|---|---|
| Check server programs | 0.04 s |
| Check map files | 0.13 s |
| Open database | 0.34 s |
| Catch up the solo world | 0.12 s |
| Start the five programs | under 0.01 s |
| Load scripts and zones | 20.55 s |

**What follows from this**

- **The new features cost no measurable start time.**
- **Map checks** take an eighth of a second, so remembering them gains nothing here. The choice stays in Settings, off, for storage that is much slower at opening files. A changed, restored or uncertain file is always checked in full.
- **Read-ahead** saves about a second (6%) of a cold start and nothing of a warm one. It asks the system to load 818 MB while the database opens, which can cost warmth and storage time on a handheld. It stays off until cold starts on a Thor show a repeatable gain without a worse slowest start.
- **No Lua cache.** Reading and parsing all 17,946 Lua files takes 0.4 seconds, 2% of a start. A cache could not save more than that, and it could serve stale code.
- **No deferred zones.** Saved monsters, beastman kings and conquest guards are put in place when their zone loads, and the first visit to each zone would wait for that in the middle of play. Loading everything at the start stays the only mode.

**Only a handheld can tell**

Cold and warm starts on the Thor, sign-in to the first zone change, heat, frame gaps with the second screen on and off, and one against five mates. The [test route](TESTING-0.9.0.md#startup-trials) has a short procedure, and the support ZIP brings the numbers back.

Reproduce: `tests/server/startup_benchmark.py`.
