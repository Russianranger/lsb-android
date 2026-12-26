#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates git python3 python3-venv python3-dev python3-yaml python3-pip python3-bcrypt build-essential ccache gcc-15 g++-15 cmake make pkg-config libluajit-5.1-dev libzmq3-dev libssl-dev zlib1g-dev libzstd-dev libdwarf-dev libjemalloc2 libjemalloc-dev mariadb-server mariadb-client libmariadb-dev-compat binutils-dev
# Python extensions use Python's configured, unversioned native compiler.
# gcc-15 alone supplies aarch64-linux-gnu-gcc-15, not aarch64-linux-gnu-gcc.
python3 - <<'PY'
import shlex, shutil, sysconfig
compiler = shlex.split(sysconfig.get_config_var('CC'))[0]
if not shutil.which(compiler):
    raise SystemExit('Missing Python extension compiler: ' + compiler)
print('Python extension compiler:', compiler)
import bcrypt
sample=b'LSB dependency check'
hashed=bcrypt.hashpw(sample,bcrypt.gensalt(rounds=4,prefix=b'2b'))
if not hashed.startswith(b'$2b$04$') or not bcrypt.checkpw(sample,hashed):
    raise SystemExit('Server account hashing check failed')
PY
# Programs compiled elsewhere for ARM64 can need the older BFD. An x86-64 server is always compiled right here.
if [ "$(dpkg --print-architecture)" = arm64 ]; then python3 "$(dirname "$0")/bfd_compat.py"; fi
apt-get clean
printf '%s\n' 'Ubuntu 26.04 ARM64 server environment' > /lsb-server-ready
printf '%s\n' 'Server account tools v2' > /lsb-server-tools-v2
printf '%s\n' 'Server dependencies v3: jemalloc runtime and build support' > /lsb-server-tools-v3
printf '%s\n' 'Server dependencies v4: exact BFD 2.45 and SFrame 2 compatibility' > /lsb-server-tools-v4
