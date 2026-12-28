# The frame rate control (0.10.0)

**Steady 30, 60, or automatic, with the game world at its real speed and without the stall once a second.** Off by default: a launch with the game's own timing loads nothing and changes nothing. The timing is tested with a model of the client's timing on Windows and on ARM with both translators, the stall with PlayOnline's official library on ARM. [The first session on the Thor](#the-first-session-on-the-thor-26-december-2026) confirmed both with the real client.

## How the client keeps time

The client runs its timing code once per drawn frame. It waits with `Sleep` and `GetLocalTime`, which counts whole milliseconds, averages the last four frames, cuts the result off to whole sixtieths of a second, and moves the world by that amount. A divisor sets the target: 2 is 30 FPS, 1 is 60.

Two things follow.

- **It misses its own target a little.** Whole milliseconds and sleeps that end late cost about half a frame a second at 30, and more at 60. Time lost to a long frame is never made up.
- **A slow frame slows the world down.** At divisor 1 the smallest step is one sixtieth. At 50 FPS the world runs at 83% of its speed, at 40 FPS at 67%. A plain 60 FPS switch is only right while 60 is held.

This is public knowledge, not taken from game files: [XI on Anything](https://github.com/ff-on-anything/xi-on-anything) (MIT, Joshua Tyree) documents the timing and the places where it lives, and the frame rate add-ons for Ashita and Windower have set the same divisor for years.

## What the control does

`windows/frame-rate.c` becomes `frame-rate.dll`. It loads like the startup trace, through a temporary copy of the loader, and only when a frame rate is chosen.

Once per frame, at the end of the client's own timing code, it

1. **waits to an even beat**, by the high resolution clock, and never catches up in a burst,
2. **measures the time that has really passed** and gives the world that many whole sixtieths. The rest is carried over to the next frame.

So the world runs at its real speed at any frame rate, and one long frame no longer costs the frames after it.

**One instruction is replaced, in memory only.** Before that, the control must find the end of the timing code and the divisor by their shape, each exactly where it expects them, with the constant 60.0 in place, and then see the client use the same object in its first frames. If anything differs, it leaves the client as it is, at its own 30 FPS, and says why in the support ZIP. Files are never changed.

**The lobby stays at 30.** The title and character screens count frames that were made for 30.

**Short waits.** The client waits for its worker threads with `Sleep(1)`, which costs a whole millisecond even when the worker is done at once. The first waits in a row are 50 and 200 microseconds now. After twenty they are a millisecond again.

**Automatic** starts at 60. It goes to 30 after three seconds below 50 FPS, or when Android reports severe throttling. It tries 60 again after ten seconds if a frame's work fits into 20 ms at that point, and waits twice as long after each failed try, up to two minutes. Heat ends when Android is back at light throttling.

**FEX needs 64-bit x87 for this.** The app switches it on with any of the new choices. Full 80-bit precision costs 85 to 100 times more in the code that moves characters.

**A few things run twice as fast at 60**, because the client counts frames for them: the blinking chat cursor, menu cursors, the network icon. This is the same with any 60 FPS add-on.

## Fewer trips to Wine's server

Wine answers many Windows calls in a second process, and the game's main thread waits for the trip there and back. [The recording from the Thor](frame-stalls-0.9.1.md#the-recording-25-december-2026) shows four kinds of calls that come again and again, although their answer is already known. `windows/game-chores.h` answers them inside the game.

| Calls | Cost on the Thor | Now |
|---|---|---|
| **Network.** PlayOnline's library asks for the table of network interfaces, twice in a row, and for three sets of traffic counters | 80 to 100 ms, once a second | Answered from memory once the same question has come back four times. A helper thread at the lowest priority asks again every ten seconds |
| **Locks.** The library guards its data with about ten pairs of lock and unlock | 2.4 ms per frame | The main thread takes them without asking Wine, until another thread wants one or there is a second handle to it. Then that lock is Wine's again, for good |
| **Input.** Every look at keyboard or mouse makes Wine collect new input first | 1.9 ms per frame | Left out if input was collected less than four milliseconds ago, as the game's own message check has just done |
| **Window.** The client asks for the size of a window part, and Wine loads three fonts to answer | 1.5 ms per frame | Kept for ten seconds |

**This only redirects pointers in the import tables of the running modules.** Every part stands alone and stays off if its pointer is not there. None depends on the version of the client, so a client with unknown timing gets them as well.

**What the library sees** can be up to ten seconds old. Android 10 and later keep apps from reading the traffic counters anyway, so little is lost. A refusal comes back with the same error as before.

## In step with the display

The game's clock and the display's clock drift apart. Whenever frames arrive close to the moment at which Android picks up the next picture, some refreshes repeat a frame and others skip one, for seconds at a time.

`DisplayLock.java` measures the real length of a refresh and where the frames arrive in it, from Android's own timeline (Android 13 and later). Twice a second it sends the game's control the length of a sixtieth on this display, and a correction of at most half a percent.

The capture helper takes up to 120 pictures a second in these sessions. At 60, its own clock would hold frames back after every late one.

## What was measured

**The client's timing model** (`tests/windows/frame-pacer.h`), with 4 ms of work per frame unless noted:

| Load | Client's own timing | With the control |
|---|---|---|
| 30, with a 60 ms stall every second, as on the Thor | 28.5 FPS, world at 95% | 30.0 FPS, world at 100% |
| 60, easy scene | 58.4 FPS, world at 97% | 60.0 FPS, world at 100% |
| 60, 20 ms per frame | 50 FPS, world at 83% | 50 FPS, world at 100% |
| 60, 25 ms per frame | 40 FPS, world at 67% | 40 FPS, world at 100% |
| 60, with a 60 ms stall every second | not measured | 57.6 FPS, world at 100% |

The first row ran on ARM through the whole launch, the other rows of the client's own timing under Wine on a PC. The Thor itself showed 28.6 to 28.9 FPS with the game's own timing.

**From the program to the screen** (`tests/runtime/paced_display.py`), on ARM with FEX, DXVK 2.7.1 and the capture helper: 60.0 FPS, and all 540 frames of nine seconds arrive in the pixels that Android reads. 95% of them within 17.8 ms of the one before.

**Through PRoot, as on the Thor** (`tests/runtime/paced_frames.py`), with its syscall filter and without: 60.0 FPS, with every frame within 0.4 ms of its 16.7.

**In step with the display** (`tests/DisplayLockTest.java`), simulated at 60 and 120 Hz with clocks that differ by up to 0.09%: without the lock up to 4.5% of all frames are shown too long or not at all, up to 399 in one stretch. With it, none.

**From a late frame on**, a picture waited 5 ms for the old 60 per second capture. It waits 1.5 ms now (`scripts/test-capture-events.py`).

**Without the trips to Wine's server** (`tests/windows/game-chores-check.c`, `check_chores` in `tests/runtime/paced_frames.py`), on ARM with FEX, inside PRoot with its syscall filter:

| | Before | Now |
|---|---|---|
| The official library's step once a second, with 21 network interfaces | 14.5 to 21.2 ms | below 0.5 ms from the fifth second on |
| Locks, input and window size, a model of one frame | 0.90 ms | 0.02 ms |
| The same without the filter | 4.51 ms | 0.05 ms |

The library is the one from Square Enix's public installer, driven by a small test program. It is not part of this repository. In 80 rounds, two threads that wanted the same lock never held it at the same time. Three deliberately broken versions fail that test. The launch tests go through the whole start with a stand-in client that asks all four kinds of questions, also with both recorders on.

**On ARM** (Neoverse N2, FEX, DXVK 2.7.1), with a synthetic scene of a busy town's 12,200 Direct3D calls:

| Question | Result | Consequence |
|---|---|---|
| What do the Direct3D calls cost the game's thread? | 1.6 to 2.2 ms per frame | A separate thread or a filter for them is not worth its risk |
| What does relaxed memory ordering gain? | About a tenth of that | It stays strict |
| What does polling a worker with `Sleep(1)` cost? | About 1 ms per wait | Short waits |
| What does full x87 precision cost? | 3.2 ms for 1024 vertices, 0.04 ms with 64 bits | 64 bits required |

## The first session on the Thor, 26 December 2026

333 seconds at **60 FPS** with 0.10.0, from the title screen into the world. The client was recognised. Android reported no throttling at any point.

| Measured | Result |
|---|---|
| Average while the target was 60 | 57.2 FPS over 301 seconds |
| Quiet stretches, 204 of these seconds | 59.6 to 60.0 FPS |
| Two busy stretches of about half a minute each | 39 to 51 FPS, with 20 to 26 ms of work per frame |
| The world's speed | 99.99% |
| Work per frame, median | 11.5 ms of the 16.7 that 60 FPS leaves |
| Frames that took more than one and a half times their share | 3.0% |
| The stall once a second | Gone. In quiet stretches, the longest frame in six seconds took 18 to 43 ms, mostly around 21 |
| Frames in step with the display | 74 to 94%, with a median of 83% |
| The library's questions about the network | 1,917 answered from memory. The longest real answer took 23 ms |
| Locks, input, window size | 88,498 locks, 21,120 looks at the input and 31,629 sizes without a trip to Wine's server |

The busy stretches ([0.11.0](busy-places-0.11.0.md)) and the step with the display are what is left to work on. For the two starts that failed afterwards, see [0.10.1](client-start-0.10.1.md).

## Reading the support ZIP

`runtime/frame-rate.json`, and with its session under `runtime/sessions/`:

| Field | Meaning |
|---|---|
| `state` | `pacing` is good. `unavailable` has a `reason`, and the client kept its own timing |
| `at_60`, `at_30` | Seconds, FPS and `work_ms` at each target. Work below 16.7 ms leaves room for 60 |
| `late_percent` | Frames that took more than one and a half times their share |
| `world_speed_percent` | 100 is right |
| `frames_corrected_percent` | Frames that the client alone would have moved by the wrong amount |
| `changes` | When automatic mode changed the rate, and why: `too_slow`, `heat`, `fits_again` |
| `timeline` | The session in at most sixty steps: seconds, target, FPS, work, longest frame, late frames, loading |
| `chores` | The calls that no longer go to Wine's server. Each part has `active`, how often it was asked and how often it was not. `network.slowest_ms` is the longest real answer |
| `visibility`, `compared` | Since 0.11.0: [busy places](busy-places-0.11.0.md#reading-the-support-zip) |
| `last_error` | Since 0.10.1: the last error in the game's process, as module and offset. It says why the game stopped only if it did stop |

`runtime/heat.json` holds Android's throttling status every ten seconds, for every session. The native display report has three new values: `refresh_ms`, `post_before_deadline_ms` and `frames_in_step_percent`.

**Find frame stalls** works together with the control. Its wait counts as sleeping, under the name `frame-rate.dll!Sleep`, and a stall is a frame over 28 ms while the target is 60.

## What only the device can tell

1. What fills the frames in the two busy stretches. **Answered on 27 December:** the game waits for the graphics chip, and [0.11.0 ends that](busy-places-0.11.0.md).
2. The heat after half an hour at 60.
3. Why only 83% of the frames are in step with the display, where the simulation has 100.
