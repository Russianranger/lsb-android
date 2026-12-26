#!/bin/bash
# Build the small Ubuntu system that the server, the game and the launcher run in on SteamOS.
# Needs root and mmdebstrap. Usage: runtime.sh <output folder>
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
out=$(realpath -m "$1"); root=$out/root
mirror=${LSB_UBUNTU_MIRROR:-http://archive.ubuntu.com/ubuntu}

packages=(
    # server
    python3 python3-yaml python3-bcrypt ca-certificates mariadb-server mariadb-client binutils
    libluajit-5.1-2 libzmq5 libssl3t64 zlib1g libzstd1 libjemalloc2 libmariadb3 libstdc++6 libdwarf1
    # what LandSandBoat's database tool imports, so that preparing a world needs neither pip nor a network
    git python3-git python3-colorama python3-zmq python3-mariadb-connector
    # game: Wine's own dependencies and the graphics driver
    mesa-vulkan-drivers libvulkan1 vulkan-tools libx11-6 libxext6 libxrandr2 libxi6 libxcursor1 libxcomposite1
    libxinerama1 libxxf86vm1 libxrender1 libxfixes3 libgl1 libegl1 libfreetype6 libfontconfig1 libpulse0
    libasound2t64 libsdl2-2.0-0 libxtst6 libudev1 libgnutls30t64 x11-utils xauth
    # launcher
    python3-cairo fonts-dejavu-core fonts-noto-core
    # used when the host has no bubblewrap of its own
    bubblewrap
)
options=('path-exclude=/usr/share/doc/*' 'path-include=/usr/share/doc/*/copyright' 'path-exclude=/usr/share/man/*'
    'path-exclude=/usr/share/locale/*' 'path-exclude=/usr/share/info/*' 'path-exclude=/usr/share/fonts/truetype/noto/*')
for font in NotoSans-Regular NotoSans-Medium NotoSans-SemiBold NotoSans-Bold NotoSerif-Regular NotoSerif-Bold; do
    options+=("path-include=/usr/share/fonts/truetype/noto/$font.ttf")
done

rm -rf "$root"; mkdir -p "$out"
mmdebstrap --variant=minbase --format=directory --components=main,universe \
    --include="$(IFS=,; echo "${packages[*]}")" --aptopt='APT::Install-Recommends "false"' \
    "${options[@]/#/--dpkgopt=}" resolute "$root" \
    "deb $mirror resolute main universe" "deb $mirror resolute-updates main universe" "deb $mirror resolute-security main universe"

# Folders that the launcher mounts into this read-only system.
for path in state server-run server-logs input data prefix session client logs probe opt/{wine,lsb,lsb-server,lsb-deck,lsb-world}; do
    mkdir -p "$root/$path"
done
install -m 644 "$here/../../server/hosts" "$root/etc/hosts"
: > "$root/etc/resolv.conf"; rm -f "$root/etc/localtime"; : > "$root/etc/localtime"
echo lsb-deck > "$root/etc/hostname"
chroot "$root" dpkg-query -W -f '${Package}\t${Version}\t${source:Package}\t${source:Version}\n' > "$out/packages.txt"
cp "$out/packages.txt" "$root/usr/share/lsb-packages.txt"

# Nothing a normal user could not unpack or later delete.
rm -rf "$root"/dev/* "$root"/var/lib/apt/lists/* "$root"/var/cache/{apt,debconf,ldconfig}/* "$root"/var/log/* "$root"/var/lib/mysql/* "$root"/tmp/* "$root"/run/*
find "$root" -xdev \( -type b -o -type c -o -type p -o -type s \) -delete
find "$root" -xdev -perm /6000 -type f -exec chmod u-s,g-s {} +
chmod -R u+rwX,go+rX "$root"
# Every link stays inside the folder, wherever the folder is unpacked.
python3 - "$root" <<'PY'
import os, sys
root = os.path.realpath(sys.argv[1])
for folder, folders, files in os.walk(root):
    for name in folders + files:
        path = os.path.join(folder, name)
        if not os.path.islink(path):
            continue
        target = os.readlink(path)
        inside = os.path.normpath(root + target if target.startswith('/') else os.path.join(folder, target))
        if inside != root and not inside.startswith(root + '/'):
            raise SystemExit('Link leads outside: ' + path + ' -> ' + target)
        if target.startswith('/'):
            os.unlink(path)
            os.symlink(os.path.relpath(inside, folder), path)
PY
tar -C "$out" --sort=name --mtime='2026-01-01 00:00Z' --owner=0 --group=0 --numeric-owner --no-acls --no-xattrs -cf - root \
    | zstd -q -T0 "-${LSB_ZSTD_LEVEL:-19}" -o "$out/runtime.tar.zst" -f
du -sm "$root" | cut -f1 > "$out/runtime.mb"
ls -l "$out/runtime.tar.zst"
