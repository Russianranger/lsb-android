import os,pathlib,platform,shutil,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
CC=shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')

@unittest.skipUnless(CC and platform.system()=='Linux' and platform.machine() in ('x86_64','aarch64'),'needs a Linux compiler')
class WineWakeups(unittest.TestCase):
 def test_library_ends_only_the_waits_of_wine(self):
  with tempfile.TemporaryDirectory() as t:
   t=pathlib.Path(t);flags=['-std=gnu11','-O2','-Wall','-Wextra','-Werror','-fPIC','-pthread']
   build=lambda *a:subprocess.run([CC,*flags,*map(str,a)],check=True)
   build('-shared','-nostdlib','-fno-stack-protector','-ftls-model=initial-exec',ROOT/'native/wine-wakeups.c','-o',t/'liblsb-wakeups.so')
   build('-shared','-DSTAND_IN',ROOT/'tests/wine_wakeups.c','-o',t/'ntdll.so')
   build(ROOT/'tests/wine_wakeups.c',t/'ntdll.so','-Wl,-rpath,'+str(t),'-o',t/'check')
   # Without the library the very first wait never ends. That proves the check can fail.
   with self.assertRaises(subprocess.TimeoutExpired):subprocess.run([t/'check'],stdout=subprocess.DEVNULL,timeout=1.5)
   r=subprocess.run([t/'check'],env=dict(os.environ,LD_PRELOAD=str(t/'liblsb-wakeups.so')),capture_output=True,text=True,timeout=60)
   self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertIn('WAKEUPS PASS',r.stdout)

if __name__=='__main__':unittest.main()
