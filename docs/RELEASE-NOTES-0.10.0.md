# LSB Android 0.10.0

Android version code 95. Launcher update only. No server rebuild, no new import, and the solo world is unchanged. It contains everything from 0.9.1, which was never released by itself.

**Not yet tested on a device.** Nothing about the frame rate changes until you choose it: the game's own 30 FPS stays the default.

## Choose the frame rate

**Settings → Display & performance → Game frame rate**, or **☰ → Frame rate** while the game runs.

- **30 FPS steady.** An even 30, where the game's own timing ends up at 28 to 29. No more heat than before.
- **60 FPS.** Smoother, and warmer.
- **Automatic.** 60 where it can be held, 30 where it cannot or when the device is hot.

With all three, the game world keeps its real speed when frames are slow. A plain 60 FPS switch slows the world down whenever 60 is not reached.

The new timing changes one instruction in the running game's memory, never a file. If it does not recognise the client version, the game keeps its own 30 FPS and the support ZIP says why. The title and character screens always stay at 30. As with any 60 FPS add-on, a few small things blink or move twice as fast at 60, such as the chat cursor.

## Smoother on the screen

- The game's frames follow the display's own clock, so none is shown twice or left out (Android 13 and later, with the new frame rates).
- Pictures reach the screen sooner after a late frame.
- The game waits less for its own helper threads.

## From 0.9.1

- **Find frame stalls**, under **Settings → Diagnostics & capture**, records what holds up slow frames in one session. The result is part of the support ZIP.
- **Give the game priority.** The server runs at lower priority once it is ready and leaves the three fastest cores to the game.
- **The full 720 lines.** The bottom 26 lines of the game window are no longer cut off.

The support ZIP now also holds the frame rate and the device's heat of the last sessions, as numbers only.

[How it works and what was measured](frame-rate-0.10.0.md) · [Test route](TESTING-0.10.0.md)
