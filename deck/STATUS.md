# Status of the Steam Deck version

Branch `Steam-deck`, based on 0.10.0. Everything here was tested on x86-64 Linux PCs without a Deck, without graphics hardware
and without game files. **It has not run on a Steam Deck yet.** A small program stands in for the game: it uses the same loader
options, sign-in, Direct3D 8, DirectSound, XInput and window as Final Fantasy XI.

## Works, and is checked by GitHub on every push

`tests/deck/smoke.sh` installs the finished package on a clean Ubuntu 24.04 machine and plays through the real launcher. A second
run repeats the first start, the panels and the updates on Arch Linux, the family that SteamOS belongs to (bash 5.3, systemd 263,
bubblewrap 0.13):

| What | How it is checked |
|---|---|
| Installer | a folder with spaces and an apostrophe in its name, as a normal user |
| First start step by step | new world with downloaded maps, game folder, Windows environment, account |
| Move from LSB Android | a complete session backup in the app's own format; no download needed |
| Controller | a virtual controller like Steam's, through the kernel: launcher, game and RB for the panels |
| Picture, sound, settings | 1280 × 800 through DXVK in software, a tone at the sound server, FFXI's registry values |
| Companion panels | with a character in the world: new squadmate, live map with floors, inventory, guilds |
| Sleep | twelve nights of nine hours; the character stays in the world |
| Backups | make one, go back to it, report without passwords |
| Leaving | world saved, nothing left running |
| Real xiloader 2.2.0 | downloaded, checked, signs in to the world |
| Updates | newer version beside the present one, damaged download refused, `data/` untouched, the world moved into a newer one, way back |

Checked by hand in a simulated Deck: the same play-through inside Valve's compositor, started by Steam's process tree and with
Steam's environment (`LSB_SMOKE_RUN`), **Exit game**, no network at all, KDE's handling of the installer icon, the frame rate control
on Wine 11 (all of `tests/windows/frame_rate_check.py`). The ARM64 server build and the app's own tests pass on this branch.

## Open

1. **First run on a Deck.** Real graphics speed, Steam Input's defaults, sound through PipeWire, real sleep, and Final Fantasy XI
   itself. After that: the new frame rates, on LCD and OLED. The game's own 30 is the default, as in the app. **Help → Save a report** collects what is needed to find problems.
2. A release to download from. The workflow can publish the pre-release `steam-deck` (`publish` input), which also makes
   **Look for a new version** work. It has not been started.
3. Not carried over from the app: updating the game files through PlayOnline, and building the server from another source revision.
   Update the game in LSB Android or on a PC, then choose the folder again under **Game → Replace the game files**.
4. Artwork for the Steam library.

## For the next session

- `deck/README.md` explains the structure. The host script is `deck/lsb`; the launcher's modules are in `deck/launcher`.
- `python3 -m unittest discover -s /data/tests` runs `tests/deck/test_launcher.py` in the launcher's sandbox
  (`lsb shell launcher …`, with the files copied to `data/tests`).
- The compiled world is cached by GitHub under a key made from `deck/package/server.sh`, `server/bootstrap.sh`, `server/bfd_compat.py`,
  `server/android-build.cmake`, `server/source-patches.json`, `server/incremental.py` and `server/solo_world/**`. A change there
  costs about 45 minutes, everything else about 10.
- Results on GitHub: the log of the job `check` contains all steps, and a contact sheet of the launcher's pages as base64 after `sheet`.
