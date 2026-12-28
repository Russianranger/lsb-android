# Two failed starts on the Thor (0.10.1)

**On 26 December 2026, the first session with 0.10.0 ran well, and the next two starts failed for two different reasons.** The first was a hidden fault in how the FEX translator and Wine work together. It could stop any start, and also a running game. It is found, reproduced and fixed. The second was a crash of the game while **Find frame stalls** was recording. The recorder itself had caused it, and that is repaired. No game file was ever changed.

| Session | Setting | Result |
|---|---|---|
| 20:01 | 60 FPS | 333 seconds. 57.2 FPS on average while the target was 60, and the stall once a second is gone. [Numbers](frame-rate-0.10.0.md#the-first-session-on-the-thor-26-december-2026) |
| 20:14 | 60 FPS | Stopped before the game: "Syscall-filter baseline changed; disable Runtime syscall filtering and relaunch" |
| 20:15 | 60 FPS and Find frame stalls | The game crashed about ten seconds after its first frame |

**Confirmed on 27 December with 0.10.1:** two starts without a stuck graphics test, and five minutes with **Find frame stalls** without a crash. `fex_lost_wakeups` says that the app ended the test's lost wait after 50 ms, both times. [The sessions](busy-places-0.11.0.md#two-sessions-with-0101-27-december-2026)

## The start that got stuck

**The message named the wrong thing.** No setting had changed. Before each start, the app draws eight test frames with DXVK 2.7.1. That test stood still for 45 seconds, the app fell back to DXVK 2.5.3, and faster file access is only cleared for use with 2.7.1.

**Why it stood still.** Wine gives every thread one wake-up flag. Its locks and condition variables put the thread in a queue and then wait for that flag. In a 32-bit program under FEX, two sets of locks share the flag: the program's, and those inside FEX itself.

1. A thread of the program puts itself in the queue.
2. Before its wait begins, FEX has to translate the next few instructions and waits for a lock of its own, on the same thread.
3. The program sends its wake-up now. FEX's wait takes it, sees that its own lock is not free yet, and goes on waiting.
4. The program's thread begins its wait. It is out of the queue already, so no later wake-up reaches it either. It sleeps for good.

FEX translates most while a program starts and many threads run their first instructions. That is why a short test right at the start is hit most, and a running game less.

**What the app does now**

- **No thread sleeps through a wake-up for good.** `native/wine-wakeups.c` becomes a small library that is loaded before Wine. When a thread has waited for 50 milliseconds without being woken, it gets a wake-up and looks again, after that once a second. Windows allows such early returns from every wait of this kind, and programs have to expect them. A lost wake-up now costs a moment. FEX, Wine and the game are unchanged, and FEX keeps its strict memory ordering.
- **A graphics test that gets stuck is repeated**, up to three times, before the app falls back to another version. A test that fails is not repeated.
- **The message says what happened** if the test does not pass: start again, and only if that does not help, change the setting.

| On ARM, with the app's own graphics test | Runs | Stuck |
|---|---|---|
| Without the library | 770 | 24 |
| With the library | 1,800 | 0, the longest took 0.55 s |

A small program provokes the fault on purpose, by making FEX translate the critical step again in every round. Without the library it stood still for good in three of three tries, before round 500, with both threads asleep in this wait. With the library it finished all 3,000 rounds in three of three. In a gentler variant, one thread in 6,000 slept on. A second normal wake-up did not bring it back, and a direct one did.

## The crash with Find frame stalls

The game's own thread stopped with an access violation (c0000005) at the second loading step after the character selection. None of the eight sessions before had crashed. One of those was a recording with 0.9.1, 221 seconds long.

**The recorder had written into the game's program code, in memory.** Since 0.10.0 it also looked for the addresses of Windows functions in the game's own memory, to measure functions that the game had looked up by name. It took every writable part of a module for data. The code of the client's main module is writable while it runs, though, and it holds about 800,000 numbers. By chance, a few of them look like the address of a function. The recorder replaced those, in the middle of instructions.

| Module, loaded in the app's own runtime | What the recorder of 0.10.0 would replace |
|---|---|
| PlayOnline's library, whose code is not writable | The four functions it was meant to find, and nothing else |
| The main module from Square Enix's public installer (December 2018) | Three places, all of them wrong: one in the game's code, two in its packed part |

The owner's client is newer, so the exact place that failed is not known. The session fits, though: it had 23 measuring points more than the recording with 0.9.1, and the intended additions explain at most 14 of them.

**The recorder of 0.10.1 touches only what the one of 0.9.1 touched.** The test game now has such a number in its data, and one in the middle of its code. The recorder of 0.10.0 fails that test. The price is that calls which PlayOnline's library looked up by name count as its own code again, as in 0.9.1.

**If the game stops by itself again,** the message on the screen names the place, and `runtime/frame-rate.json` has it under `last_error`: the kind of error, the module with the offset, and up to seven places that had called. `windows/crash-note.h` takes this note when one of the new frame rates is chosen. It holds no addresses, paths or contents of the game's memory. A place in `frame-rate.dll`, `frame-profile.dll` or `d3d8.dll` is for this project to repair.

## How it is checked

- `tests/windows/frame-loop.h` holds the pointer and the two numbers that no recorder may change. It runs on Windows, and on ARM with FEX and Box64.
- `tests/runtime/test_wine_wakeups.py` runs the library without Wine: waits end early once, then once a second, a wait with its own limit keeps that limit, real wake-ups arrive at once, and every other call of every other library stays as it is.
- Every start checks the real thing. A thread that nobody wakes has to come back, and `fex_lost_wakeups` in `runtime/runtime-state.json` says after how many milliseconds. Without the library it takes two seconds, because then a helper of the test ends it. The ARM jobs require it in containers and inside PRoot, with its syscall filter and without.
- `tests/runtime/test_supervisor.py` repeats a stuck test with real processes, and checks the messages.
- `tests/windows/frame-rate-check.c crash` makes an error that a program expects, one that is none, and a real one a few calls deep. The note has to name that place. `rate-crash` in `tests/runtime/launching.py` lets a stand-in game crash after a whole launch, with both recorders on, and checks the message on the screen.

`graphics_check_stuck` in `runtime/runtime-state.json` lists each graphics test that had to be repeated, with the step at which it stood still. An empty list is normal.
