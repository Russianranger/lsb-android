# LSB on Steam Deck

Your LandSandBoat world and Final Fantasy XI on a Steam Deck with SteamOS: in one folder, without root, in Game Mode
and without a network. It uses the same server, solo features and Windows helpers as LSB Android.

What was tested and what is still open is in [STATUS.md](STATUS.md).

## Install

You need about 4 GB for LSB, and about 17 GB for the game files. The internal drive or a card that the Deck itself has
formatted will do. Do this in Desktop Mode.

1. In LSB Android, stop the game and the server, and use **Tools → Backup and recovery → Export complete session backup**.
   Bring the file to the Deck with a cable, a card or a drive. It holds your characters, the world, the game files, macros and map files.
2. Get the package. Until there is a release, open the newest successful run of
   [Steam Deck package](https://github.com/Russianranger/lsb-android/actions/workflows/deck-build.yml?query=branch%3ASteam-deck+is%3Asuccess)
   while signed in to GitHub, download **LSB-Deck** at the bottom of its page, and extract it.
3. Open **Install LSB** in the extracted folder and let KDE start it, or run `bash install.sh` there in Konsole. It asks where
   LSB should live, and opens it.
4. Choose **Bring everything from LSB Android** and pick the file. Then choose your account and enter its password once.
   Without a backup, the same page takes you through a new world, a folder with the installed game, and an account.
5. Choose **Add LSB to Steam**. In Game Mode it is in the library under **Non-Steam**.

The game files are your own. LSB does not contain or download them.

## Play

- **Play** wakes the world and opens the game. The first start takes about half a minute, the next one a few seconds.
- **RB** opens the companion panels over the game: squadmates, live map, inventory, guilds, actions and the frame rate.
  B goes back to the game. Another button or F12 can do this too (**Game → Companion panels**).
- STEAM + X opens Steam's keyboard for the chat.
- Leave through **Leave**, or through Steam's **Exit game**. Both save the world. The power button is safe as well.

LSB makes a backup of the world when you leave, once a day, and keeps the newest five. **Settings → Look for a new version**
installs updates beside the present version; **Go back to the version before** is on the same page.

Something wrong? **Help → Save a report** writes one file without passwords or game files.

## The folder

```
lsb  LSB.desktop            what Steam and the menu start
app/<version>/              launcher, server tools, Windows helpers; app/current points to the one in use
lib/                        the Linux runtime, Wine and the compiled world server
data/                       yours: world, game, backups, settings. Updates never change it
```

The only thing outside is one entry in the desktop's menu. To move LSB, close it, move the folder, start `lsb` there and add
it to Steam again. To remove it, delete the folder and the menu entry. SteamOS updates do not touch it, and it does not touch
SteamOS.

## How it works

- `lsb` is a host script. It starts three sandboxes (bubblewrap) from one small Ubuntu 26.04 system: the **world**, the
  **game** (Wine 11, DXVK, the Deck's own GPU through that system's Mesa) and the **launcher** (Python, SDL2, Cairo).
- The world runs as a systemd user unit, because Steam ends a game by killing its whole process tree. It watches a lock
  that the script holds, and saves and stops by itself when the script is gone.
- Launcher and game stay inside Steam's process tree, because that is how Game Mode decides which windows belong to the game.
- The world listens on 127.0.0.1 only.
- The launcher talks to the script through a pipe in `data/launcher/run`. The game's sign-in goes through a pipe and is never
  written to a log. The password for the local account is kept in `data/launcher/settings.json`, readable by you only.

| Folder | Content |
|---|---|
| `lsb`, `lsb-start`, `install.sh` | host script, the small file that a shortcut starts, installer and updater |
| `launcher/` | the launcher and the companion panels |
| `package/` | builds the runtime, the server and the package; `THIRD-PARTY.md` lists what is inside |
| `../server`, `../runtime`, `../windows` | shared with LSB Android |
| `../tests/deck` | tests, and `smoke.sh`, which installs a package and plays through it with a stand-in for the game |

GitHub builds, installs and plays through every push to this branch: `.github/workflows/deck-build.yml`.
