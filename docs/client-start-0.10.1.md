# Two failed starts on the Thor (0.10.1)

**On 26 December 2026, the first session with 0.10.0 ran well, and the next two starts failed for two different reasons.** The first was a hidden fault in how the FEX translator and Wine work together. It could stop any start, and also a running game. It is found, reproduced and fixed. The second was a crash of the game while **Find frame stalls** was recording. Its cause is not proven, but the recorder is back to what is known to work.

| Session | Setting | Result |
|---|---|---|
| 20:01 | 60 FPS | 333 seconds. 57.2 FPS on average while the target was 60, and the stall once a second is gone. [Numbers](frame-rate-0.10.0.md#the-first-session-on-the-thor-26-december-2026) |
| 20:14 | 60 FPS | Stopped before the game: "Syscall-filter baseline changed; disable Runtime syscall filtering and relaunch" |
| 20:15 | 60 FPS and Find frame stalls | The game crashed ten seconds after its window had opened |

## The start that got stuck

**The message named the wrong thing.** No setting had changed. Before each start, the app draws eight test frames with DXVK 2.7.1. That test stood still for 45 seconds, the app fell back to DXVK 2.5.3, and faster file access is only cleared for use with 2.7.1.

**Why it stood still.** Wine gives every thread one wake-up flag. Its locks and condition variables put the thread in a queue and then wait for that flag. In a 32-bit program under FEX, two sets of locks share the flag: the program's, and those inside FEX itself.

1. A thread of the program puts itself in the queue.
2. Before its wait begins, FEX has to translate the next few instructions and waits for a lock of its own, on the same thread.
3. The program sends its wake-up now. FEX's wait takes it, sees that its own lock is not free yet, and goes on waiting.
4. The program's thread begins its wait. It is out of the queue already, so no later wake-up reaches it either. It sleeps for good.

FEX translates most while a program starts and many threads run their first instructions. That is why the test of a few seconds was hit so often, and a game that runs hardly ever.

**What the app does now**

- **No thread sleeps through a wake-up for good.** `native/wine-wakeups.c` becomes a small library that is loaded before Wine. When a thread has waited for 50 milliseconds without being woken, it gets a wake-up and looks again, after that once a second. Windows allows such early returns from every wait of this kind, and programs have to expect them. A lost wake-up now costs a moment. FEX, Wine and the game are unchanged, and FEX keeps its strict memory ordering.
- **A graphics test that gets stuck is repeated**, up to three times, before the app falls back to another version. A test that fails is not repeated.
- **The message says what happened** if the test does not pass: start again, and only if that does not help, change the setting.

| On ARM, with the app's own graphics test | Runs | Stuck |
|---|---|---|
| Without the library | 770 | 24 |
| With the library | 1,800 | 0, the longest took 0.55 s |

In a program that provokes the fault on purpose, a second normal wake-up did not bring the thread back. A direct one did.

## The crash with Find frame stalls

The game's own thread stopped with an access violation (c0000005) at the second loading step after the character selection. None of the eight sessions before had crashed. One of those was a recording with 0.9.1, 221 seconds long. So this was the first session in which the recorder of 0.10.0 ran, and the first in which it ran together with the new frame rates.

**What had changed in the recorder.** Since 0.10.0 it also looked for function addresses in the game's own memory and put its measuring points there, and it measured nine more Direct3D calls. A number in the game's data can look like the address of a function and be something else. Whether that happened here cannot be proven without the game's files.

**The recorder of 0.10.1 touches only what the one of 0.9.1 touched.** It leaves the game's data alone, and a test checks it: with the recorder of 0.10.0, that test fails. The price is that calls which PlayOnline's library looked up by name count as its own code again, as in 0.9.1. Whether the recorder and the new frame rates get along on the device is only known after the next recording.

**If the game stops by itself again,** the message on the screen names the place, and `runtime/frame-rate.json` has it under `last_error`: the kind of error, the module with the offset, and up to seven places that had called. `windows/crash-note.h` takes this note when one of the new frame rates is chosen. It holds no addresses, paths or contents of the game's memory. A place in `frame-rate.dll`, `frame-profile.dll` or `d3d8.dll` is for this project to repair.

## How it is checked

- `tests/runtime/test_wine_wakeups.py` runs the library without Wine: waits end early once, then once a second, a wait with its own limit keeps that limit, real wake-ups arrive at once, and every other call of every other library stays as it is.
- Every start checks the real thing. A thread that nobody wakes has to come back, and `fex_lost_wakeups` in `runtime/runtime-state.json` says after how many milliseconds. Without the library it takes two seconds, because then a helper of the test ends it. The ARM jobs require it in containers and inside PRoot, with its syscall filter and without.
- `tests/runtime/test_supervisor.py` repeats a stuck test with real processes, and checks the messages.
- `tests/windows/frame-rate-check.c crash` makes an error that a program expects, one that is none, and a real one a few calls deep. The note has to name that place. `rate-crash` in `tests/runtime/launching.py` lets a stand-in game crash after a whole launch, with both recorders on, and checks the message on the screen.

`graphics_check_stuck` in `runtime/runtime-state.json` lists each graphics test that had to be repeated, with the step at which it stood still. An empty list is normal.
