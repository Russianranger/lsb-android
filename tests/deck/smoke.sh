#!/bin/bash
# Install the finished package and play through it from the first start to leaving, with a stand-in for the game:
#
#   smoke.sh <folder with the package> <empty folder> [fresh] [again] [sleep] [android] [update] [loader]
#
# Needs a display, the user's own systemd, and `python3 scripts/build-launcher.py --tests`. Nothing of a real
# installation is touched: the home folder is inside the empty folder. LSB_SMOKE_RUN can hold a command that starts it, such as
# Steam's own in gamescope.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); package=$(cd "$1" && pwd); work=$(mkdir -p "$2" && cd "$2" && pwd); shift 2
[ $# -gt 0 ] || set -- fresh again sleep android update loader
export HOME=$work/home LSB_TEST_ALLOW_SOFTWARE=1 LSB_NO_START=1
folder="$work/Tony's card/LSB"; data=$folder/data
mkdir -p "$HOME/Downloads"

section() { printf '\n######## %s (%s)\n' "$*" "$(date +%T)"; }
running() { pgrep -u "$(id -u)" -fa 'wineserver|mariadbd|xi_map|xi_connect|manager.py|supervisor.py' | cut -c1-200 | sort || true; }
quiet() {   # nothing may be left behind after leaving
    ! systemctl --user is-active -q lsb-world || { echo 'The world is still running'; exit 1; }
    local left; left=$(comm -13 <(echo "$1") <(running))
    [ -z "$left" ] || { echo "Still running:"; echo "$left"; exit 1; }
    echo 'ok: nothing was left running'
}
play() {   # play <name> <steps of drive.py>
    local name=$1 code before; shift; section "$name: $*"; before=$(running)
    mkdir -p "$data/tests"; cp "$here"/*.py "$data/tests/"; rm -f "$data/tests/result"
    code=0; LSB_TEST_DRIVER="/data/tests/drive.py $*" LSB_TEST_NAME=$name timeout 1500 ${LSB_SMOKE_RUN:-} "$folder/lsb" || code=$?
    cat "$data/launcher/logs/launcher.log"
    mkdir -p "$work/shots"; cp "$data"/tests/shots/*.png "$work/shots/" 2>/dev/null || true
    if [ "$code" != 0 ] || [ "$(cat "$data/tests/result" 2>/dev/null)" != 0 ]; then
        section "FAILED with code $code"
        for log in "$data"/launcher/logs/*.log "$data"/world/logs/{supervisor,operation}.log "$data"/game/logs/*.log; do [ -f "$log" ] && { echo "---- $log"; tail -n 25 "$log" | cut -c1-300; }; done
        exit 1
    fi
    quiet "$before"
}

for step in "$@"; do
    case $step in
    fresh)
        section 'Install'
        bash "$package/install.sh" --folder "$folder" < /dev/null
        "$folder/lsb" version; du -sm "$folder"
        section "The launcher's own tests, in its sandbox"
        mkdir -p "$data/tests"; cp "$here"/*.py "$data/tests/"
        "$folder/lsb" shell launcher python3 -m unittest discover -s /data/tests
        python3 "$here/stand_in.py" client "$HOME/Downloads/stand-in"
        play fresh fresh leave;;
    again)   # with what Steam tells a game when Steam Input is on
        SDL_GAMECONTROLLER_IGNORE_DEVICES=0x28de/0x1205,0x28de/0x1142 SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD=1 SteamDeck=1 play again again party leave
        grep -q '"name": "Testa"' "$data/launcher/players.json"; echo 'ok: the first page knows the new character';;
    android)
        section 'A backup as LSB Android writes it, from the world that was just made'
        newest=$(ls -t "$data"/world/state/checkpoints/*/database.sql.gz | head -n 1); gunzip -c "$newest" > "$work/world.sql"
        python3 "$here/stand_in.py" backup "$HOME/Downloads/stand-in" "$work/world.sql" "$HOME/Downloads/lsb-complete-session.zip" "$data/world/state/mesh-cache"
        ls -l "$HOME/Downloads"
        rm -rf "${work:?}/data-first"; mv -T "$data" "$work/data-first"
        play android android leave
        [ ! -d "$data/world/state/mesh-cache" ] || du -sm "$data/world/state";;
    sleep)
        section 'The Deck sleeps nine hours, twelve times'
        before=$(running); "$here/sleep.sh" "$folder" "$work"; quiet "$before";;
    loader)
        section 'The real loader, without a game behind it'
        rm -rf "${HOME:?}/Downloads/without-loader"; cp -r "$HOME/Downloads/stand-in" "$HOME/Downloads/without-loader"; find "$HOME/Downloads/without-loader" -name xiloader.exe -delete
        play loader loader leave
        for log in "$data"/game/logs/loader*.log; do echo "---- $(basename "$log")"; tail -n 15 "$log" | cut -c1-200; done;;
    update)
        section 'A newer version, a damaged one, and the way back'
        . "$here/update.sh";;
    esac
done
section 'Everything passed'
