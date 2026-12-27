# LSB Android 0.10.1

Android version code 96. Launcher update only. No server rebuild, no new import, and your settings stay as they are.

Two starts with 0.10.0 failed on the Thor. This release is the answer to both.

- **The start no longer gets stuck.** Now and then a thread missed its wake-up and slept for good, first of all in the short graphics test before the game. The app then blamed **Runtime syscall filtering**, which had nothing to do with it. Such a thread now wakes up by itself within a moment. The same fault could also have stopped a running game.
- **If the graphics test still gets stuck, the app repeats it** instead of giving up, and the message says what really happened.
- **Find frame stalls no longer crashes the game.** The recorder of 0.10.0 overwrote a few numbers in the running game's program code that only looked like addresses. Now it leaves the game's memory alone. No file was ever changed, so there is nothing to repair.
- **If the game stops by itself, the message names the place.** The support ZIP has the details, without any contents of the game's memory.

**60 FPS works on the Thor.** The first session ran at 57 FPS on average and at a steady 60 for most of it. The short stop once a second is gone.

[What happened and how it was found](client-start-0.10.1.md) · [Test route](TESTING-0.10.1.md) · [The new frame rates](RELEASE-NOTES-0.10.0.md)
