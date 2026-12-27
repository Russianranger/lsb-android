#!/usr/bin/env python3
"""Build the small ARM64 glibc preloads without changing the pinned Wine runtime."""
from pathlib import Path
import shutil, subprocess, os
root=Path(__file__).resolve().parents[1]
out=root/'out/runtime-probes';out.mkdir(parents=True,exist_ok=True)
cc=shutil.which('clang')
local=root/'.tools/clang/usr/lib/llvm-18/bin/clang'
if not cc and local.exists():
 cc=str(local)
 os.environ['LD_LIBRARY_PATH']=str(root/'.tools/clang/usr/lib/x86_64-linux-gnu')
 os.environ['PATH']=str(local.parent)+':'+os.environ['PATH']
if not cc: raise SystemExit('Install clang and lld to build the ARM64 preloads.')
def build(source,name,*extra):
 subprocess.run([cc,'--target=aarch64-linux-gnu','-fuse-ld=lld','-std=c11','-O2','-Wall','-Wextra','-Werror','-fPIC','-shared','-nostdlib','-fno-stack-protector',*extra,'-Wl,-soname,'+name,str(root/source),'-o',str(out/name)],check=True)
build('native/gamepad.c','liblsb-gamepad.so')
build('native/wine-wakeups.c','liblsb-wakeups.so','-ftls-model=initial-exec')
print('Built ARM64 SDL gamepad bridge and Wine wake-up limit')
