# The once-a-second stall on the Thor (0.9.1)

**Answered: once a second, PlayOnline's library asks Windows for the list of network interfaces, and the game waits for it.** Under Wine that takes 80 to 100 ms on the heat-limited Thor. 0.10.0 answers from memory instead. The next section has the recording and the proof. The rest of this page is what was known before, and how the profile works.

## The recording, 25 December 2026

One session with 0.9.1, 221 seconds and 4,328 frames, on a Thor with a broken fan.

| Measured | Result |
|---|---|
| Average | 19.9 FPS, and 27.7 without the long frames. The processor was held back by heat |
| The stall | Every 1.01 to 1.07 s, from the first to the last second: two waits of 30 to 52 ms and 42 to 51 ms, with one small memory block taken in between and given back after |
| The main thread in the long frames | Running for 36% of the time. During the step itself it waited for Wine's server |
| Regular calls of every frame | 2.4 ms for the library's own locks, 1.9 ms for two repeated looks at keyboard and mouse, 1.5 ms for the size of one window part. Together 5.8 of 36 ms |

**The call is `GetIfTable`.** The official library from Square Enix's public installer, run in the app's own runtime with Wine's call trace on, calls it twice every 1005 ms: first for the size of the table, then for its content. `GetIpStatistics`, `GetTcpStatistics` and `GetUdpStatistics` follow.

**Why it is so slow here.** For each network interface, Wine tries to open two system files. Inside PRoot, every attempt stops the process several times, even if Android then refuses it. In the same runtime on a fast ARM server, one call takes 0.4 ms without PRoot, 1.2 ms inside PRoot, and 6.8 ms there with 21 interfaces. Android devices usually have many of them, most of them virtual, and a handheld's processor needs longer for each stop. How many the Thor has is not known.

**Why the profile did not name it.** The library had looked the function up by name before the profile was ready, so its time looked like the library's own code. Since 0.10.0 the profile says whether a stretch without calls was work or a wait. 0.10.0 also looked for such functions in the game's own memory. That changed numbers in the game's code as well and crashed it, so [0.10.1 leaves the game's memory alone](client-start-0.10.1.md#the-crash-with-find-frame-stalls).

[What 0.10.0 does about it](frame-rate-0.10.0.md#fewer-trips-to-wines-server)

## What was known before

**The game loses 1 to 1.4 FPS to one long frame a second. Everything else already runs at 30.** Source: one support ZIP from the Thor with 0.9.0 and its six recorded sessions.

| Measured | Result |
|---|---|
| Average of each session | 28.60 to 28.88 FPS |
| The same sessions without their long frames | 29.78 to 30.01 FPS |
| Normal frame | 33.3 to 33.6 ms |
| Long frame | About 60 ms, and 80 to 94 ms when it meets the server's 400 ms tick |
| Time between two long frames | Never under 1000 ms, spread evenly up to about 1040 ms |
| Frames lost between the game and the screen | None that matter: 5,878 shown of 5,905 captured |

**What follows from this**

- **The step runs in the game client's own loop.** A check that asks once per frame whether 1000 ms have passed gives exactly this spread: 1000 ms plus up to one frame. A separate timer, or a helper that sleeps for a second, does not.
- **The server makes it longer.** The extra 20 to 30 ms follow a 400 ms clock that matches LandSandBoat's scheduler. Whether that is the shared processor or the work of a network packet is not proven.
- **Which step it is, the logs cannot say.** These are ruled out: the picture upload, the display bridge, the window observer, the controller bridge, the server supervisor's own loop, DXVK, the loader, and repeated failures of DLLs, COM or Windows calls.
- **Wine's logging is not worth cutting.** It writes 247 to 666 lines in a whole session, whether that lasts three minutes or nine. Without them, a failed start could no longer be explained.

## The profile

**Settings → Diagnostics & capture → Find frame stalls** records one game session and then switches itself off. It has two halves.

**In the game** (`windows/frame-profile.c`), a small DLL times every Windows, Direct3D 8, DirectInput and DirectSound call that the game's main thread makes, and the time the game spends in its own code between two calls. It also keeps the slow calls of the game's worker threads. It loads like the startup trace: through a temporary copy of the loader that is deleted afterwards. No game file or instruction changes, only pointers in this one process, and none in the game's own data. If it cannot be attached, the game starts without it.

**Outside the game** (`runtime/frame_profile.py`), a sampler reads the kernel's view of the same thread: running, waiting for a core, blocked in a system call, or stopped by PRoot. Less often it also looks at the game's other threads, Wine's server, PRoot, the display and the game server. The client's main thread waits for its own worker threads with many short sleeps, so the slow step may be in one of them.

**What is recorded:** function names from import tables, call sites relative to a module, counts, durations, system call numbers and kernel wait names. A slow call that names a file keeps only a hash, the length, the folder depth, the drive letter and the extension. No paths, file contents, addresses, window titles, input or account text.

## Reading `frame-profile.json`

It is in the support ZIP under `runtime/`, and with its session under `runtime/sessions/`.

| Field | Meaning |
|---|---|
| `finding` | The answer: a `call` with its caller, `game_code` between two calls, `unmeasured_wait` if the thread mostly waited there, `mixed`, `no_stalls`, or a reason why there is none. For a call that only waits, `busy_meanwhile` names who was working |
| `suspects` | What stalled frames spend more time on than normal ones. `slow_every_ms` near 1000 marks the culprit |
| `own_code` | The longest stretches without a call, with the calls before and after. `thread` says how much of it was work, and `every_ms` how regular it is |
| `other_threads` | Slow calls of the game's worker threads that fall into the stalls. The first one is `worker_call` in the finding |
| `work_ms` | Work in a normal frame, without sleeping and presenting. At or below 16.7 ms there is room for 60 FPS |
| `kernel` | `during_stalls` against `other_frames`. High `waiting_for_cpu_percent` means too few cores, high `stopped_by_proot_percent` means PRoot. `busier_during_stalls` lists the other threads and processes |
| `fps` | The average, and the average without stalls. Loading screens do not count |

Frames over 48 ms are stalls. Frames over 250 ms are loading, and are kept apart so that they cannot hide the stall.

## How the profile is checked

A synthetic game (`tests/windows/frame-loop.h`) paces its frames like the client and stalls about once a second in six ways: a slow Windows call, one that it had looked up by name long before and that counts as its own code, its own code, short sleeps until a busy worker is done, the same for a worker that is stuck in a call, and not at all. The report has to name the right one. Every awkward kind of call (x87 and 64-bit results, callbacks, `longjmp`, ten arguments, tail jumps, error codes, registers and stack) gives the same result with and without the profile, on two threads, and so do the system's real Direct3D 8, DirectInput and sound objects. CI runs this on Windows, and on ARM with Wine 10, FEX and Box64, in containers and under PRoot.

## Next

1. Done in 0.10.0: the step is known and answered from memory, with [steady 30, 60 or automatic](frame-rate-0.10.0.md). **Proven on the Thor means 29.9 FPS or better over ten minutes in town, without the once-a-second stall, and with a working fan.**
2. The next recording, with 0.10.1 or later, shows what is left. In normal frames too, the main thread spent about a quarter of its time waiting in a futex.
3. Holding 60 in towns, starting from `work_ms`.
