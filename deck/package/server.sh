#!/bin/bash
# Compile the solo server for x86-64 with the app's own server tools, so that a Deck needs no compiler.
# Runs as root inside a throwaway ubuntu:26.04 system: server.sh <repository> <output folder>
set -euo pipefail
src=$(realpath "$1"); out=$(realpath -m "$2"); jobs=${LSB_JOBS:-$(nproc)}
revision=6d5a5137024e21602e37032f6e55a682971329be   # the same "supported solo source" that the app fetches
mkdir -p "$out" /state /server-run /server-logs /input /opt/lsb-server
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod +x /usr/sbin/policy-rc.d
bash "$src/server/bootstrap.sh"
apt-get install -y --no-install-recommends zstd
cp -a "$src/server/." /opt/lsb-server/

python3 - "$revision" <<'PY'
import sys, tarfile, time, urllib.request
revision = sys.argv[1]
address = f'https://github.com/LandSandBoat/server/archive/{revision}.tar.gz'
for attempt in range(4):
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers={'User-Agent': 'lsb-deck-build'}), timeout=120) as answer:
            with tarfile.open(fileobj=answer, mode='r|gz') as archive:
                archive.extractall('/input', filter='data')
        break
    except OSError:
        if attempt == 3:
            raise
        time.sleep(5)
PY

cat > /server-run/request.json <<EOF
{"action":"build-source","jobs":$jobs,"solo_world":true,"database":"xidb","local_zones":true,
 "source_identity":{"repository":"LandSandBoat/server","ref":"base","commit":"$revision","origin":"LandSandBoat/server @ $revision"}}
EOF
touch /server-logs/operation.log; tail -n +1 -F /server-logs/operation.log & log=$!
code=0; python3 -u /opt/lsb-server/manager.py || code=$?
kill $log
cp -r /server-logs /server-run/status.json "$out/"
[ $code = 0 ] || { cat /server-run/status.json; exit $code; }

cp /state/source-build/server/android-build.json "$out/build.json"
tar -C /state/source-build --sort=name --owner=0 --group=0 --numeric-owner -cf - server | zstd -q -T0 "-${LSB_ZSTD_LEVEL:-19}" -f -o "$out/world.tar.zst"
ls -l "$out"
