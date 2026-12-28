# Busy places (0.11.0)

**Where many characters stood, the game waited for the graphics chip again and again, and its main thread ran on a middle core. 0.11.0 ends both.** Both are tested on Windows and on ARM. What they bring on the Thor is an estimate until the next session there: 56 to 59 FPS from the first change, and close to a steady 60 with the second.

## Two sessions with 0.10.1, 27 December 2026

Both starts worked, no graphics test got stuck, and the recorder ran for five minutes without a crash. Android reported no throttling.

| At **60 FPS** | Without the recorder | With Find frame stalls |
|---|---|---|
| Length at 60 | 394 s | 255 s |
| Average | 57.4 FPS | 54.5 FPS |
| Quiet places | 60.0 FPS, 7 to 13 ms of work per frame | 60.0 FPS |
| The busy place, 80 to 90 seconds | 43 to 57 FPS, 50 on average, with 16 to 23 ms of work | 36 to 56 FPS, 45 on average, with a median of 22 ms |

60 FPS leaves 16.7 ms per frame.

**The recorder named the place.** Three quarters of the extra time in slow frames passed outside every call that it measured. The longest of these pauses came right after the client had copied a very small picture, and its thread was asleep for most of them. That is a wait, not work.

**It also showed where the game ran:** on cores 3, 4 and 6 of the Snapdragon 8 Gen 2 in nearly all of 32,646 looks, and never on core 7, the fastest.

## 1. No more waiting for the graphics chip

**What the client does.** Before it draws a character, it checks every few frames whether something stands in front of it. It draws a test picture of 16 by 16 pixels, copies it, and reads the copy at once. The graphics chip works behind the program, so every such reading stops the game until the chip has caught up. One character costs one reading, and a busy place has dozens of them. [XI on Anything](https://github.com/ff-on-anything/xi-on-anything) (MIT, Joshua Tyree) describes this check, and answers it late on Android for the same reason.

**What happens now.** `windows/visibility.h` gives the client the picture of the same character's *last* check, which has long been finished, and keeps the new one for the next time. So an answer is a few frames old.

- **A character that is new** counts as visible. If something stands in front of it, the picture on the screen is right anyway, because the chip draws nearer things over it.
- **A character goes out of sight** only after two checks in a row say so. One late picture must not make somebody flicker.
- **The client's own copy is always made as well.** Anything that does not look exactly like such a check gets that one and waits as before: another size, another thread, a second check of the same character in one frame, or a character that cannot be told.
- **Nothing is searched for.** The character is the object that the client works with at that moment, and it points to the copy. Only an import slot and four entries of Direct3D's method tables change, in memory. A place in the client's code is neither needed nor changed.

**What you can see of it:** somebody who steps out from behind a wall can appear a few frames late.

**What it saves**, on ARM with FEX and DXVK 2.7.1. A model of the check draws and reads real pictures there, and 2,880 of 2,880 answers are right in both columns:

| | The client's own way | Now |
|---|---|---|
| One reading | 1.03 ms | 0.001 ms |
| A scene with eight checks per frame | 10.9 ms | 3.3 ms |
| The same scene with Box64 | 11.6 ms | 3.4 ms |

On the Thor, the pauses after these copies took 7.9 of 29.2 ms in the slow frames of the busy place. Only the three longest of each frame are in the report, so the real share is larger. With 25 to 35% less work, the 3,602 recorded frames of that place come to 56 to 59 FPS instead of 45. If the fastest core shortens the rest by another 15%, which is only an assumption, they come to 59 to 60.

## 2. All cores for the game, the fastest for its main thread

**Android puts cores to sleep that have little to do.** When a program asks at that moment which cores it may use, Linux leaves the sleeping ones out. Wine asks once, when its first program starts, and holds every later thread to that answer. If the fastest core was asleep just then, the game never got it back for the whole session. In all five reports, at least one core was missing from the same question at the server's start.

`windows/client-launch.c` now hands out all cores before the game starts. `loader-process.json` says which ones Wine had seen, and which ones it was given.

**That alone is not enough.** The main thread also waits a lot, so Android's scheduler never finds it busy enough for the fastest core and keeps it on a middle one. `runtime/game_cores.py` gives it the fastest core, and keeps the game's other threads, Wine's server, the display and PRoot off that core. It looks every two seconds, because Android may give all cores back when the app returns to the screen.

- **Heat comes first.** When Android reports moderate throttling, the main thread goes back to the other cores until there is none left. In every session so far, the Thor reported no throttling and gave no further numbers, so nobody knows yet whether it would.
- **A core that is held back is not the fastest.** If the system, or a power mode, limits its clock speed so far that another core is faster, the main thread goes back as well.
- **A chip without one clearly faster core is left alone.** At most one other core may come within 5%.
- **The server** leaves the three fastest cores to the game as before, but counts the sleeping ones now. Until now it could end up on three cores instead of five.

## 3. A recorder that shows the gain

With **Find frame stalls**, the game goes without one of the two changes for six seconds, twice a minute: first the visibility checks, then the core. Each stretch is compared with the seconds right before and after it, so the place and the people in it are the same. The result is in `frame-rate.json` under `compared`. These seconds stay out of the search for stalls. While it records, the frame rate can drop for a moment.

It also measures two things that it could not see before: the time that the game's own code takes after each call, and the reading of these test pictures.

## Switches

| Where | What |
|---|---|
| **Settings → Display & performance → Quick visibility checks** | On by default. Works with the frame rates 30 FPS steady, 60 and Automatic |
| **Game menu → Frame rate** | The same switch, for the running game |
| **Settings → Display & performance → Fastest core for the game** | On by default, for every launch |

A launch with **the game's own timing** still loads nothing into the game. It gets the cores, because these are given from outside.

## How it is checked

- **The client's own function** ran from its first to its last instruction in the app's runtime on ARM, with FEX, against a stand-in graphics chip. It came from the official main module of December 2018 in Square Enix's public installer, which is not part of this repository. In its own way: 800 checks, 800 waits. With earlier pictures: 2,400 checks, no wait, no wrong answer, and every character recognised.
- `tests/windows/visibility-check.c` is a model of the client's check with the character in each of the four registers in which it can be. The stand-in chip (`visibility-d3d.c`) runs two frames behind and counts every reading that comes too early. Every answer is compared with the picture that it must be. It runs on Windows, and on ARM with FEX inside PRoot.
- `visibility-screen.exe` is the same model with real pictures: DXVK 2.7.1 with FEX and Box64 on ARM.
- With the recorder on top, the same program checks the comparison from end to end: the game leaves a change out, the runtime takes the core away for that time, and the report shows the difference.
- `tests/runtime/test_game_cores.py` runs the placement against an imitation of the kernel's files: heat, refusals, new threads, a system that takes the core back. `tests/runtime/paced_frames.py` does it with a real program inside PRoot: its main thread stayed on the given core except for the seconds of the comparison, and Wine's server, the display and every other thread stayed off it.
- `tests/runtime/launching.py` goes through whole launches with both changes on.

## Reading the support ZIP

`runtime/frame-rate.json`:

| Field | Meaning |
|---|---|
| `visibility.from_earlier` | Checks that were answered without a wait. `read_us` is what one took |
| `visibility.own_way` | Checks that waited as before, with `own_way_ms` each. They belong to a recording's comparison, or the switch was off |
| `visibility.unknown_character` | Should be 0. Otherwise this client keeps its characters somewhere else, and nothing is gained |
| `visibility.waited_anyway` | Answers that still took more than 0.3 ms. A few are fine |
| `compared` | After a recording: work and FPS with and without each change, and `saves_ms` per frame |

`runtime/game-cores.json`:

| Field | Meaning |
|---|---|
| `state` | `placed` is good. `left_to_system`: no core is clearly faster. `refused`: Android did not allow it |
| `awake_at_start` | The cores that Wine would have kept the game on |
| `on_fast_core_percent` | How often the main thread was seen on the fastest core |
| `released_for_heat`, `hot_seconds` | How often and how long heat took that core away |
| `released_for_limit`, `limited_seconds` | The same for a clock limit that made another core faster |
| `clock_mhz`, `graphics` | Clock speeds and limits of each kind of core, and how busy the graphics chip was |

`runtime/frame-profile.json` has `busiest_code`, `frames_left_out_to_compare`, and under `kernel` `stopped_in`: what PRoot had stopped the main thread for.

## What only the device can tell

1. What both changes really bring in the busy place. The `compared` part of the next recording says it.
2. Whether the fastest core gets warmer over half an hour.
3. Whether somebody seems to flicker or to appear late.

**Next candidates**, once that is known: memory for moving geometry that the processor can read quickly, the remaining stops by PRoot, and the many small file questions while an area loads.
