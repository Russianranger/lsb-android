# LSB on SteamOS (prototype)

Runs the managed server and the Windows client on x86-64 Linux from one folder. No root, no `pacman`, nothing
outside the folder. It reuses `server/`, `runtime/` and `windows/` from this repository.

Status: tested on x86-64 Linux with software graphics and stand-in game files. Not yet run on a Steam Deck.

## Files

| File | Purpose |
|---|---|
| `lsb-deck` | What the Steam shortcut starts. Starts the world as a systemd user service, opens the game, then stops the world. |
| `lsb-client` | The game sandbox. Must stay a child of Steam's launch, or Game Mode does not show its window. |
| `import_android_backup.py` | Reads a complete session backup from the Android app: game files, macros, database and rules. |

## Folder layout

```
lsb-deck  lsb-client
rootfs/          Ubuntu 26.04 x86-64 with MariaDB and Python (server half)
client-rootfs/   the same system with Mesa and X libraries (game half); one shared folder works for both
wine/            Wine 11, amd64 WoW64
backend/         server/ from this repository
client/backend/  runtime/ from this repository
client/probe/    the Windows helpers, DXVK and check scripts
client/game/     the prepared client
client/prefix/   the Windows environment
state/ run/ logs/ tmp/   the world and its working files
```

## Commands

```
lsb-deck play     start the world, open the game, save and stop when it closes
lsb-deck start    start the world alone and leave it running
lsb-deck stop     save and stop
lsb-deck status
```

`play` reads the sign-in from standard input, in the form the Android app already uses (`LSBLOGIN1`).

## Rules that keep it working

- Clear `LD_PRELOAD` and `LD_LIBRARY_PATH` before a sandbox starts. Steam sets both.
- One sandbox per Windows environment. `prefix.lock` enforces it.
- Never store a path from outside the sandboxes. The folder has to be movable.
- Stop the world through `run/stop` and wait. A signal to the sandbox would end it before the database is flushed.
