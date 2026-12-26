# LSB Android 0.9.1

Android version code 94. Launcher update only. No server rebuild, no new import, and the solo world is unchanged.

The game runs at 28.6 to 28.9 FPS on the Thor because one frame a second takes two to three times as long as the others. This release finds the step behind it and removes two smaller costs.

- **Find frame stalls.** A new switch under **Settings → Diagnostics & capture** records what holds up slow frames in the next game session, then switches itself off. The result is part of the support ZIP. It holds function names and times, never files, input or account data.
- **Give the game priority.** Once the server is ready, it runs at lower priority and leaves the three fastest cores to the game. Loading is as fast as before. On by default, under **Settings → Server**.
- **The full 720 lines.** The game is set to 1280×720, but its window had only 694 lines, because the window frame did not fit on the screen as well. The bottom 26 lines stayed empty. The frame was already removed at the start, and now the window also gets its configured size back.

[What the logs show and how the profile works](frame-stalls-0.9.1.md) · [Test route](TESTING-0.9.1.md)
