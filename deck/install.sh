#!/bin/bash
# Install LSB on a Steam Deck, or bring an installation up to date.
#
#   bash install.sh [--folder <folder>] [--from <folder with the downloaded files>]
#
# Nothing is written outside the chosen folder, except one entry in the desktop's menu.
# The folder's data/ (world, game, backups, settings) is never changed here. A new version is unpacked beside the
# old one and takes its place only when it is complete. The old one stays for one version.
set -Eeuo pipefail
release=${LSB_RELEASE:-https://github.com/Russianranger/lsb-android/releases/download/steam-deck}
folder='' from='' status=''

say() { printf '%s\n' "$*"; [ -z "$status" ] || printf 'say %s\n' "$*" >> "$status"; }
fail() {
    printf 'LSB: %s\n' "$*" >&2; [ -z "$status" ] || printf 'error %s\n' "$*" >> "$status"
    [ -z "${LSB_PAUSE:-}" ] || read -r -p 'Press Enter to close this window. ' _ < /dev/tty || true   # started from an icon: the text must stay
    exit 1
}
trap 'fail "The installation stopped in line $LINENO. The version in use stays as it was."' ERR
percent() { [ -z "$status" ] || printf 'percent %s\n' "$1" >> "$status"; }
megabytes() { echo $(( ($1 + 1048575) / 1048576 )); }
free_megabytes() { df -Pm "$1" | awk 'NR==2{print $4}'; }

choose_folder() {
    local options=("$HOME/LSB") card answer index=1 existing='' seen=' '
    for card in /run/media/deck/* /run/media/*; do   # SteamOS may show the same card under two paths
        [ -d "$card" ] && [ -w "$card" ] && mountpoint -q "$card" || continue
        [[ $seen != *" $(readlink -f "$card") "* ]] || continue
        seen+="$(readlink -f "$card") "; options+=("$card/LSB")
    done
    for card in "${options[@]}"; do [ -e "$card/app/current" ] && existing=$card; done
    if [ -n "$existing" ]; then folder=$existing; say "Found LSB in $folder"; return; fi
    [ -r /dev/tty ] && [ -w /dev/tty ] || { folder=${options[0]}; return; }
    {
        echo; echo 'Where should LSB live? It needs about 4 GB, and 17 GB more for the game files.'
        for card in "${options[@]}"; do printf '  %d) %s   (%d GB free)\n' "$index" "$card" "$(( $(free_megabytes "$(dirname "$card")") / 1024 ))"; index=$((index + 1)); done
        printf 'Number, or a folder of your own [1]: '
    } > /dev/tty
    read -r answer < /dev/tty || answer=1
    case ${answer:-1} in
        *[!0-9]*) folder=$answer;;
        *) [ "${answer:-1}" -ge 1 ] && [ "${answer:-1}" -le ${#options[@]} ] || fail 'There is no such number'; folder=${options[$((${answer:-1} - 1))]};;
    esac
}

fetch() {   # fetch <file> <target> <expected bytes>
    if [ -n "$from" ]; then
        [ -f "$from/$1" ] || fail "$1 is missing in $from"
        cp -f "$from/$1" "$2"; return
    fi
    if [ -n "$status" ]; then
        curl -fL --silent --show-error --retry 5 --retry-delay 3 -C - -o "$2" "$release/$1" & local pid=$!
        while kill -0 $pid 2>/dev/null; do [ "$3" = 0 ] || percent $(( $(stat -c %s "$2" 2>/dev/null || echo 0) * 100 / $3 )); sleep 1; done
        wait $pid || fail "The download of $1 stopped. Check the connection and try again."
    else
        curl -fL --progress-bar --retry 5 --retry-delay 3 -C - -o "$2" "$release/$1" || fail "The download of $1 stopped. Run this again to continue it."
    fi
}

unpack() {   # unpack <kind> <id> <sha256> <bytes> <file> <target>
    local archive=$folder/download/$5 part=$6.part
    [ -d "$6" ] && return   # it only gets this name when it is complete
    if [ -n "$from" ] && [ -f "$from/$5" ]; then archive=$from/$5   # no second copy of what is already here
    elif [ ! -f "$archive" ] || [ "$(stat -c %s "$archive")" != "$4" ]; then
        # Go on where the last try stopped, unless that file cannot be the beginning of this one.
        [ -f "$archive" ] && [ "$(stat -c %s "$archive")" -gt "$4" ] && rm -f "${folder:?}/download/$5"
        say "Downloading $1 ($(megabytes "$4") MB)"; fetch "$5" "$archive" "$4"
    fi
    say "Checking $1"
    if [ "$(sha256sum < "$archive" | cut -d' ' -f1)" != "$3" ]; then
        [ "$archive" = "$folder/download/$5" ] && rm -f "${folder:?}/download/$5"
        fail "$5 is damaged. Run this again to get it anew."
    fi
    say "Unpacking $1"
    rm -rf "${part:?}"; mkdir -p "$part"
    tar -xf "$archive" -C "$part" --strip-components=1 --no-same-owner
    sync -f "$part"; mv -T "$part" "$6"
    rm -f "${folder:?}/download/$5"
}

shortcuts() {
    cp -f "$folder/app/current/deck/lsb-start" "$folder/lsb"; chmod +x "$folder/lsb"
    "$folder/lsb" shortcuts
}

main() {
    while [ $# -gt 0 ]; do
        case $1 in
        --folder) folder=$2; shift 2;;
        --from)   from=$(cd "$2" && pwd); shift 2;;
        --status) status=$2; shift 2;;
        *)        fail "Unknown option: $1";;
        esac
    done
    [ -z "$status" ] || : > "$status"
    [ "$(uname -m)" = x86_64 ] || fail 'This version is for the Steam Deck and other x86-64 PCs'
    [ "$(id -u)" != 0 ] || fail 'Please run this as your normal user. It never needs root.'
    local tool; for tool in tar zstd xz sha256sum curl flock; do command -v $tool > /dev/null || fail "$tool is missing on this system"; done
    local here; here=$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" 2>/dev/null && pwd) || here=''
    if [ -z "$from" ] && [ -n "$here" ] && [ -f "$here/components.txt" ] && [ -n "$(find "$here" -maxdepth 1 -name 'runtime-*.tar.*' -print -quit)" ]; then from=$here; fi
    [ -n "$folder" ] || choose_folder
    case $folder in *[\"\$\`\\%]*|*$'\n'*) fail 'Please choose a folder without quotes, dollar, percent and backslash signs in its name';; esac
    mkdir -p "$folder/download" "$folder/app" "$folder/lib"; folder=$(cd "$folder" && pwd)
    exec 5> "$folder/.install.lock"; flock -n 5 || fail 'Another installation is running in this folder'

    # Links and programs are needed, which cards in Windows formats do not have.
    rm -f "$folder/.probe"; { ln -s probe "$folder/.probe" && printf '#!/bin/sh\n' > "$folder/.probe.sh" && chmod +x "$folder/.probe.sh" && "$folder/.probe.sh"; } 2>/dev/null \
        || fail "This drive cannot hold programs. In Game Mode, Settings > System > Format SD Card prepares a card for the Deck."
    rm -f "$folder/.probe" "$folder/.probe.sh"
    if command -v bwrap > /dev/null; then bwrap --unshare-user --ro-bind / / true 2>/dev/null || fail 'This system does not allow bubblewrap to make a user namespace'; fi

    rm -f "$folder/download/components.txt"; say 'Looking up the version'; fetch components.txt "$folder/download/components.txt" 0
    [ "$(head -n 1 "$folder/download/components.txt")" = 'lsb-deck 1' ] || fail 'This list of files is for a newer installer. Download install.sh again.'

    local kind id sum bytes unpacked file need=512 version=''
    while read -r kind id sum bytes unpacked file; do
        case $kind in app|runtime|wine|world) ;; *) continue;; esac
        [[ $id =~ ^[A-Za-z0-9._-]+$ && $sum =~ ^[0-9a-f]{64}$ && $bytes =~ ^[0-9]+$ && $unpacked =~ ^[0-9]+$ && $file =~ ^[A-Za-z0-9._-]+$ ]] || fail 'The list of files is damaged'
        [ -d "$folder/lib/$id" ] || [ -d "$folder/app/$id" ] || need=$((need + $(megabytes "$bytes") + unpacked))
        if [ "$kind" = app ]; then version=$id; fi
    done < "$folder/download/components.txt"
    [ -n "$version" ] || fail 'The list of files is incomplete'
    [ "$(free_megabytes "$folder")" -ge "$need" ] || fail "About $((need / 1024 + 1)) GB of free space is needed in $folder"

    while read -r kind id sum bytes unpacked file; do
        case $kind in
        runtime) unpack 'the Linux runtime' "$id" "$sum" "$bytes" "$file" "$folder/lib/$id";;
        wine)    unpack 'Wine' "$id" "$sum" "$bytes" "$file" "$folder/lib/$id";;
        world)   unpack 'the world server' "$id" "$sum" "$bytes" "$file" "$folder/lib/$id";;
        app)     unpack 'the launcher' "$id" "$sum" "$bytes" "$file" "$folder/app/$id";;
        esac
    done < "$folder/download/components.txt"
    local before=''; [ -L "$folder/app/current" ] && before=$(readlink "$folder/app/current")
    ln -sfn "$version" "$folder/app/current.new"; mv -Tf "$folder/app/current.new" "$folder/app/current"
    [ -z "$before" ] || [ "$before" = "$version" ] || printf '%s\n' "$before" > "$folder/app/previous"

    # Keep this version, the one before it, and what they use.
    local path name keep="$version $before $(cat "$folder/app/previous" 2>/dev/null || true)" used
    for path in "$folder"/app/*/; do
        name=$(basename "$path"); [ "$name" = current ] || [[ " $keep " == *" $name "* ]] || rm -rf "${folder:?}/app/${name:?}"
    done
    used=$(cat "$folder"/app/*/components.txt | awk 'NF>1{print $2}' | sort -u)
    for path in "$folder"/lib/*/; do
        name=$(basename "$path"); grep -qxF "$name" <<< "$used" || rm -rf "${folder:?}/lib/${name:?}"
    done
    shortcuts
    percent 100
    say "LSB $version is ready in $folder"
    [ -n "$status" ] && return
    echo; echo "Start it with the LSB entry in the menu (Games), or with: $folder/lsb"
    if [ -n "${DISPLAY:-}" ] && [ -z "${LSB_NO_START:-}" ]; then exec 5>&-; setsid -f "$folder/lsb" > /dev/null 2>&1 < /dev/null; fi
}

main "$@"; exit   # one line, so that the whole script is read before it runs
