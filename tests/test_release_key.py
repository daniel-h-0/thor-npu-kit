# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/release-key.ps1: it never handles the password (keytool asks for it), never replaces a key, and refuses a folder inside a git
work tree. With pwsh on the host, its dry run is exercised too."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parent.parent
SCRIPT = R / "tools" / "release-key.ps1"
PWSH = shutil.which("pwsh")


class Text(unittest.TestCase):
    def setUp(self):
        # The help text may talk about the password; the code may not take one.
        text = SCRIPT.read_text(encoding="utf-8")
        self.code = re.sub(r"<#.*?#>", "", text, flags=re.S)

    def test_never_takes_a_password(self):
        for word in ("-storepass", "-keypass", "-srcstorepass", "-deststorepass", "pass:", "env:", "file:", "Read-Host",
                     "SecureString", "Get-Credential", "Start-Transcript", "Out-File", "Set-Content", "Add-Content"):
            with self.subTest(word=word):
                self.assertNotIn(word.lower(), self.code.lower())

    def test_pkcs12_rsa_4096(self):
        for want in ("'-storetype', 'PKCS12'", "'-keyalg', 'RSA'", "'-keysize', '4096'", "'-validity', '10000'"):
            with self.subTest(want=want):
                self.assertIn(want, self.code)

    def test_refusals_come_first(self):
        # The git, existing-file and console checks stand before the first keytool run.
        first = self.code.index("Invoke-Keytool $make")
        for check in ("'.git'", "already exists", "IsInputRedirected"):
            with self.subTest(check=check):
                self.assertLess(self.code.index(check), first)


@unittest.skipUnless(PWSH, "pwsh is not installed")
class DryRun(unittest.TestCase):
    def run_script(self, folder, *extra):
        return subprocess.run([PWSH, "-NoProfile", "-File", str(SCRIPT), "-Folder", str(folder), "-DryRun", *extra],
                              capture_output=True, text=True, timeout=120)

    def test_fresh_folder(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "key"
            r = self.run_script(folder)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Dry run: nothing made.", r.stdout)
            self.assertIn("-genkeypair", r.stdout)
            self.assertIn("'CN=Thor NPU Kit'", r.stdout)
            self.assertFalse(folder.exists(), "a dry run creates nothing")

    def test_inside_a_repository(self):
        r = self.run_script(R / "app" / "keys")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("inside the git work tree", r.stderr + r.stdout)

    def test_existing_key(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "thornpukit.cert.pem").write_text("")
            r = self.run_script(d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("already exists", r.stderr + r.stdout)

    def test_name_is_plain(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_script(d, "-Name", "Kit, O=Someone")
            self.assertNotEqual(r.returncode, 0)

    def test_needs_a_console(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([PWSH, "-NoProfile", "-File", str(SCRIPT), "-Folder", str(Path(d) / "key")], stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=120)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("console window", r.stderr + r.stdout)
            self.assertFalse((Path(d) / "key").exists())


if __name__ == "__main__":
    unittest.main()
