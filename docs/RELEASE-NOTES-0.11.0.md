# LSB Android 0.11.0

Android version code 97. Launcher update only. No server rebuild, no new import, and your settings stay as they are.

This release is about places where many characters stand. On the Thor, 60 FPS held everywhere except there, with 43 to 57 FPS.

- **The game no longer waits for the graphics chip** to learn which characters are hidden. In the recording of 27 December, these waits filled at least a quarter of a slow frame. A character that comes into view can now appear a few frames late.
- **The game may use every processor core, and its main thread gets the fastest.** Android puts idle cores to sleep, and Wine then left them out for the whole session. In that recording, the game was never seen on the fastest core. When Android reports heat, the app lets go of it.
- **Find frame stalls measures what both changes bring.** While it records, the game goes without one of them for six seconds, every 15 seconds and in turn. It is less smooth for that time.

Both changes are on. The switches are under **Settings → Display & performance**, and the one for the characters is also in the game menu under **Frame rate**. It works with the frame rates 30 FPS steady, 60 and Automatic.

**What to expect:** close to a steady 60 in the busy place. That is an estimate from the recording. Only a session on the Thor can confirm it.

[How it works and what was measured](busy-places-0.11.0.md) · [Test route](TESTING-0.11.0.md) · [Release notes 0.10.1](RELEASE-NOTES-0.10.1.md)
