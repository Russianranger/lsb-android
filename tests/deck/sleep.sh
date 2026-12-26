#!/bin/bash
# sleep.sh <installation> <work folder>: run the world with a wall clock that can jump, and let a character sleep through it
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) folder=$1 work=$2 data=$1/data
mkdir -p "$work/wake-bin"; rm -f "$data/world/tmp/wake" "${data:?}"/world/run/{owner.lock,stop,status.json}
gcc -O2 -shared -fPIC -o "$data/world/tmp/wake.so" "$here/wake.c" -ldl
# The launcher clears the environment of its sandboxes, so the library is handed over in front of the server tools' command.
cat > "$work/wake-bin/bwrap" <<'INNER'
#!/bin/bash
words=(); for word in "$@"; do [ "$word" = /usr/bin/python3 ] && words+=(--setenv LD_PRELOAD /tmp/wake.so --setenv LSB_WAKE_FILE /tmp/wake); words+=("$word"); done
exec "$(PATH=${PATH#*:} command -v bwrap)" "${words[@]}"
INNER
chmod +x "$work/wake-bin/bwrap"
echo '{"action":"start"}' > "$data/world/run/request.json"
PATH="$work/wake-bin:$PATH" "$folder/lsb" _world > "$work/sleep-world.log" 2>&1 & world=$!
trap 'touch "$data/world/run/stop"; wait $world || true' EXIT
for try in $(seq 300); do grep -q '"phase": "running"' "$data/world/run/status.json" 2>/dev/null && break; kill -0 $world 2>/dev/null || { tail -n 20 "$work/sleep-world.log"; exit 1; }; sleep 1; done
grep -z -q wake.so "/proc/$(pgrep -u "$(id -u)" -x xi_map | head -n 1)/environ" || { echo 'The clock is not under control'; exit 1; }
python3 -B "$here/sleep.py" "$folder" 12 9
