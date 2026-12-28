#!/usr/bin/env bash
# $1: hang, trace, plain, fixed, fixed2, wake or library
set -uo pipefail
cd "$(dirname "$0")/.."; what=$1
python3 scripts/prepare-runtime.py --release || exit 1
python3 scripts/build-launcher.py --tests > /tmp/build.log 2>&1 || { tail -20 /tmp/build.log; exit 1; }
python3 scripts/build-presentation.py guest > /tmp/presentation.log 2>&1 || { tail -20 /tmp/presentation.log; exit 1; }
mkdir -p out/fex-test/{wine,backend,probe,baseline-prefix,client,session} out/logs5/{seed,run}
tar -xzf out/fex-runtime/runtime-fex-arm64.tar.gz -C out/fex-test/wine
cp out/runtime-assets/* out/presentation/* runtime/*.py out/fex-test/backend/; cp out/fex-runtime/fex-bundle.json out/fex-test/backend/
cp out/runtime-probes/* out/fex-test/probe/; cp out/runtime-probes/liblsb-*.so out/fex-test/backend/
chmod +x out/fex-test/backend/{vulkan-probe,wineserver,x11-frame-bridge,x11-upload-check}
docker import .tools/runtime/runtime-arm64.tar.gz lsb-fex:base > /dev/null
docker run --rm --network none -v "$PWD/out/fex-test/backend:/opt/lsb:ro" -v "$PWD/out/fex-test/probe:/probe:ro" -v "$PWD/out/windows-tests:/fixtures:ro" -v "$PWD/tests/runtime:/tests:ro" \
 -v "$PWD/out/fex-test/backend/wineserver:/opt/wine/bin/wineserver:ro" -v "$PWD/out/fex-test/baseline-prefix:/prefix" -v "$PWD/out/fex-test/client:/client" \
 -v "$PWD/out/fex-test/session:/session" -v "$PWD/out/logs5/seed:/logs" lsb-fex:base sh -ec 'chown 0:0 /prefix; python3 /tests/initialization.py' > /tmp/init.log 2>&1 || { tail -30 /tmp/init.log; exit 1; }
common=(-v "$PWD/out/fex-test/backend:/opt/lsb:ro" -v "$PWD/out/fex-test/wine:/opt/wine:ro" -e LSB_TEST_ENGINE=fex -v "$PWD/out/fex-test/probe:/probe:ro" -v "$PWD/out/windows-tests:/fixtures:ro"
 -v "$PWD/tests/runtime:/tests:ro" -v "$PWD/bench:/bench:ro" -v "$PWD/out/fex-test/baseline-prefix:/baseline-prefix:ro" -v "$PWD/out/fex-test/client:/client" -v "$PWD/out/logs5/run:/logs")
if [ "$what" = ffxi ]; then
 base=https://gdl.square-enix.com/ffxi/download/us; mkdir -p out/setup out/ffxi; cd out/setup
 curl -sSf -o S.part1.exe $base/FFXIFullSetup_US.part1.exe; curl -sSf -r 0-194000000 -o S.part2.rar $base/FFXIFullSetup_US.part2.rar; ls -la
 if command -v unrar > /dev/null; then unrar e -y -n'*data1.cab' S.part1.exe . 2>&1 | grep -v '%' | tail -5; fi
 [ -s data1.cab ] || 7z e -y S.part1.exe '-ir!*data1.cab' 2>&1 | tail -8; ls -la *.cab
 cabextract -l data1.cab 2>/dev/null | grep -iE 'ffxi(main)?[.]dll' | cut -c1-120 | sed 's/^/=== cab /'
 cabextract -q -d ../ffxi -F '*[Ff][Ff][Xx][Ii][Mm][Aa][Ii][Nn].[Dd][Ll][Ll]*' data1.cab; cabextract -q -d ../ffxi -F '*[Ff][Ff][Xx][Ii].[Dd][Ll][Ll]*' data1.cab
 cd ../ffxi; for f in *; do case ${f,,} in *ffximain.dll*) mv "$f" FFXiMain.dll 2>/dev/null;; *ffxi.dll*) mv "$f" FFXi.dll 2>/dev/null;; esac; done; ls -la | sed 's/^/=== file /'; cd ../..
 mkdir -p bench/sight; cp out/windows-tests/{visibility-d3d.dll,frame-rate.dll} bench/sight/
 i686-w64-mingw32-gcc -std=gnu17 -O2 -w -municode -mconsole -Itests/windows -Iwindows -o bench/sight/ffxi-sight.exe bench/ffxi-sight.c -Lout/windows-tests -lvisibility -lwinmm -lole32 || exit 1
 docker run --rm --network none "${common[@]}" -v "$PWD/out/ffxi:/ffxi:ro" lsb-fex:base sh -ec "mkdir -p /prefix /session; python3 /tests/fex_prefix.py copy; exec python3 /bench/ffxi-sight.py" 2>&1 | grep -E '^(===|FFXI|Traceback|[A-Za-z]*Error)' | cut -c1-500
 exit 0
fi
if [ "$what" = library ]; then
 python3 bench/rar-walk.py
 i686-w64-mingw32-gcc -O2 -w -o bench/pol-pump.exe bench/pol-pump.c -lole32 -luuid -lws2_32 -lpsapi || exit 1
 python3 scripts/prepare-playonline-smoke.py || exit 1
 cp -r .tools/playonline-smoke/viewer out/viewer; chmod -R u+w out/viewer
 docker network create --internal lsb-closed > /dev/null
 hosts=(); for h in ci000 pp000 gm000 gd000 qc000 pp001; do hosts+=(--add-host "$h.pol.com:127.0.0.1"); done
 docker run --rm --network lsb-closed "${hosts[@]}" "${common[@]}" -v "$PWD/out/viewer:/viewer" lsb-fex:base sh -ec "mkdir -p /prefix /session; python3 /tests/fex_prefix.py copy; exec python3 /bench/pol-run.py" 2>&1 | grep -E '^(===|POL|Traceback|[A-Za-z]*Error)' | cut -c1-900
 exit 0
fi
cat > out/fex-test/Dockerfile <<'DOCKER'
FROM lsb-fex:base
RUN rm -f /etc/apt/sources.list /etc/apt/sources.list.d/* && printf 'deb https://deb.debian.org/debian trixie main\ndeb https://deb.debian.org/debian-debug trixie-debug main\n' > /etc/apt/sources.list && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -y -o Dpkg::Options::=--force-confold install --no-install-recommends mesa-vulkan-drivers gdb && (DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends mesa-vulkan-drivers-dbgsym libxcb1-dbgsym libx11-6-dbgsym libc6-dbg || true) && apt-get clean
DOCKER
docker build -t lsb-fex:modern out/fex-test > /tmp/docker.log 2>&1 || { tail -20 /tmp/docker.log; exit 1; }
docker run --rm lsb-fex:modern dpkg -l libxcb1 libx11-6 libc6 mesa-vulkan-drivers gdb mesa-vulkan-drivers-dbgsym 2>/dev/null | grep ^ii | awk '{print "=== package", $2, $3}'
runs=160; debug=-; looks=4
case $what in trace) runs=110; debug=-all,+vulkan,+timestamp;; plain) runs=500; looks=0;; fixed*) runs=900;; esac
script="hang-run.py ${what%2} $runs 12 $debug $looks"
if [ "$what" = wake ]; then
 script=wake-run.py; i686-w64-mingw32-gcc -O2 -w -o bench/lost-wake.exe bench/lost-wake.c || exit 1
 python3 -m unittest tests/runtime/test_wine_wakeups.py 2>&1 | sed 's/^/=== unit test here: /'
fi
docker run --rm --network none --cap-add SYS_PTRACE --security-opt seccomp=unconfined "${common[@]}" -e LSB_TEST_VULKAN_ICD=/usr/share/vulkan/icd.d/lvp_icd.json lsb-fex:modern \
 sh -ec "mkdir -p /prefix /session; python3 /tests/fex_prefix.py copy; exec python3 /bench/$script" 2>&1 | cut -c1-260
