# What the Steam Deck package contains

The package holds no Final Fantasy XI or PlayOnline files. The game comes from your own installation.

| Part | Version | Source and licence |
|---|---|---|
| Launcher, server tools, Windows helpers | this repository | [Russianranger/lsb-android](https://github.com/Russianranger/lsb-android), branch `Steam-deck` |
| World server | LandSandBoat `6d5a5137024e21602e37032f6e55a682971329be` with this repository's `server/solo_world` patches | [LandSandBoat/server](https://github.com/LandSandBoat/server), GPL-3.0. The patched source is inside `lib/world-…/` |
| Wine | 11.0, WoW64 build without changes | [Kron4ek/Wine-Builds](https://github.com/Kron4ek/Wine-Builds/releases/tag/11.0), source at [WineHQ](https://dl.winehq.org/wine/source/11.0/), LGPL-2.1 or later |
| DXVK | 2.5.3 and 2.7.1, the 32-bit `d3d8.dll` and `d3d9.dll` | [doitsujin/dxvk](https://github.com/doitsujin/dxvk/releases), zlib licence |
| Linux runtime | Ubuntu 26.04 packages without changes; the list is in `lib/runtime-…/usr/share/lsb-packages.txt` | [Ubuntu](https://packages.ubuntu.com/resolute/), one licence file for each package under `usr/share/doc/<package>/copyright`, sources from `apt-get source <package>=<version>` |

The first setup downloads two sets of map files from where LandSandBoat keeps them: navigation maps from
[LandSandBoat/xiNavmeshes](https://github.com/LandSandBoat/xiNavmeshes) and collision maps from
[InoUno/ximeshes](https://github.com/InoUno/ximeshes).
