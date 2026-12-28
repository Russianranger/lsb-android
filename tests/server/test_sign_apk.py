"""The signing helper uses the original key or nothing at all."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/sign-apk.py'


@unittest.skipUnless(shutil.which('keytool'), 'Needs a JDK')
class SigningTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.apk = self.folder / 'tested.apk'
        with zipfile.ZipFile(self.apk, 'w') as package:
            package.writestr('AndroidManifest.xml', 'fixture')

    def sign(self, key, **env):
        before = {path.name: path.read_bytes() for path in self.folder.iterdir()}
        result = subprocess.run([sys.executable, str(SCRIPT), '--apk', str(self.apk), '--keystore', str(self.folder / key), '--output', str(self.folder / 'signed.apk')],
                                capture_output=True, text=True, env=dict(os.environ, **env))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual({path.name: path.read_bytes() for path in self.folder.iterdir()}, before)
        return result.stdout + result.stderr

    def test_a_missing_key_is_reported_and_never_created(self):
        self.assertIn('Nothing was created and nothing was signed', self.sign('missing.jks'))

    def test_another_key_with_the_same_name_is_refused(self):
        subprocess.run(['keytool', '-genkeypair', '-keystore', str(self.folder / 'other.jks'), '-storepass', 'android', '-keypass', 'android', '-alias', 'lsb-preview',
                        '-keyalg', 'RSA', '-keysize', '2048', '-dname', 'CN=LSB Android Preview, O=Russianranger'], capture_output=True, check=True)
        self.assertIn('This is not the original key', self.sign('other.jks'))
        self.assertNotIn('a-private-password', self.sign('other.jks', LSB_KEYSTORE_PASSWORD='a-private-password'))


if __name__ == '__main__':
    unittest.main()
