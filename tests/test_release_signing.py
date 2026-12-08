# SPDX-License-Identifier: GPL-3.0-or-later
"""app/build.ps1 -Keystore: the release key is read where it is kept (never copied), apksigner asks for its password, and the build
fails unless the signed APK carries exactly the release certificate that docs/BUILD.md and the README publish. Every build gives the
app the id io.github.daniel_h_0.thornpukit. With pwsh on the host, the certificate reading and the early refusals are exercised too."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parent.parent
BUILD = R / "app" / "build.ps1"
ANDROID = R / "tools" / "android.ps1"
PWSH = shutil.which("pwsh")
# The certificate's SHA-256 as keytool prints it, the form the maintainer published first.
PUBLISHED = "18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23"
HEX = PUBLISHED.replace(":", "").lower()


class Text(unittest.TestCase):
    def setUp(self):
        self.code = BUILD.read_text(encoding="utf-8")

    def test_one_certificate_everywhere(self):
        m = re.search(r"^\$ReleaseCertificate = '([0-9a-f]{64})'$", self.code, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), HEX)
        for doc in (R / "docs" / "BUILD.md", R / "README.md"):
            text = doc.read_text(encoding="utf-8")
            with self.subTest(doc=doc.name):
                self.assertIn(PUBLISHED, text)
                self.assertIn(HEX, text)

    def test_release_signing_takes_no_password(self):
        # Only the local development key's lines carry passwords; every line that names the release key carries none.
        for line in self.code.splitlines():
            if "$Keystore" in line:
                with self.subTest(line=line.strip()):
                    for word in ("pass", "Read-Host", "SecureString", "Copy-Item", "Move-Item"):
                        self.assertNotIn(word.lower(), line.lower())
        release = self.code[self.code.index("'--ks', (J $Keystore)"):]
        release = release[:release.index("(J $aligned))")]
        self.assertNotIn("pass", release.lower())
        development = self.code.index("throwaway.keystore")
        for word in ("--ks-pass", "--key-pass"):
            with self.subTest(word=word):
                self.assertEqual(self.code.count(word), 1)
                self.assertGreater(self.code.index(word), development, "a password option outside the development key's signing")

    def test_refusals_come_first(self):
        first = self.code.index("Confirm-Engine")
        for check in ("'.git'", "IsInputRedirected", "test -r"):
            with self.subTest(check=check):
                self.assertLess(self.code.index(check), first)

    def test_wrong_certificate_deletes_the_apk(self):
        after = self.code[self.code.index("Get-AndroidApkCertificates"):]
        test = after.index("Test-ApkCertificate $certificates $ReleaseCertificate")
        self.assertLess(test, after.index("Remove-Item -LiteralPath $signed -Force"))
        self.assertLess(after.index("Remove-Item -LiteralPath $signed -Force"), after.index("throw"))


class AppId(unittest.TestCase):
    """The id on Android comes from aapt2's rename; the manifest keeps the Java package, so its relative class names still resolve."""
    ID = "io.github.daniel_h_0.thornpukit"

    def test_build_renames_and_checks(self):
        code = BUILD.read_text(encoding="utf-8")
        self.assertIn(f"$AppId = '{self.ID}'", code)
        link = code[code.index("& $aapt2 link"):]
        link = link[:link.index("-o $base")]
        self.assertIn("--rename-manifest-package $AppId", link)
        self.assertIn("^package: name='$([regex]::Escape($AppId))' ", code)
        self.assertIn("launchable-activity: name='thornpu\\.app\\.MainActivity' ", code)

    def test_manifest_keeps_the_java_package(self):
        manifest = (R / "app" / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn('package="thornpu.app"', manifest)
        self.assertIn('android:name=".MainActivity"', manifest)
        self.assertIn(self.ID, manifest)

    def test_install_notes_name_both_ids(self):
        text = (R / "app" / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"`{self.ID}`", text)
        self.assertIn("`thornpu.app`", text)


SAMPLE = """Signer #1 certificate DN: CN=Thor NPU Kit
Signer #1 certificate SHA-256 digest: {a}
Signer #1 certificate SHA-1 digest: 06cd3fcd63b50d4f32d44a951759a5382611ee01
Signer #1 certificate MD5 digest: d8f104f0ed170ca71e3328ff5b4da75e
"""


@unittest.skipUnless(PWSH, "pwsh is not installed")
class Pwsh(unittest.TestCase):
    def certificates(self, text, want=HEX):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "out.txt"
            f.write_bytes(text.encode("utf-8"))
            cmd = (f". '{ANDROID}'; $c = @(ConvertFrom-ApkSignerCertificates ([IO.File]::ReadAllText('{f}'))); "
                   f"'count=' + $c.Count; $c | ForEach-Object {{ 'cert=' + $_ }}; 'match=' + (Test-ApkCertificate $c '{want}')")
            r = subprocess.run([PWSH, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.split()

    def test_the_release_certificate(self):
        out = self.certificates(SAMPLE.format(a=HEX.upper()))
        self.assertEqual(out, ["count=1", f"cert={HEX}", "match=True"])

    def test_crlf(self):
        self.assertIn("match=True", self.certificates(SAMPLE.format(a=HEX).replace("\n", "\r\n")))

    def test_another_certificate(self):
        other = "4b4daa917f83c22db8e2f24f1b560116b9db63d870acf764aa6708090685bd7d"
        self.assertIn("match=False", self.certificates(SAMPLE.format(a=other)))

    def test_a_second_signer_or_a_stamp_fails(self):
        two = SAMPLE.format(a=HEX) + SAMPLE.format(a=HEX).replace("#1", "#2")
        self.assertEqual(self.certificates(two)[0], "count=2")
        self.assertIn("match=False", self.certificates(two))
        stamp = SAMPLE.format(a=HEX) + f"Source Stamp Signer certificate SHA-256 digest: {HEX}\n"
        self.assertIn("match=False", self.certificates(stamp))
        rotated = f"Signer (minSdkVersion=33, maxSdkVersion=2147483647) certificate SHA-256 digest: {HEX}\n" + SAMPLE.format(a=HEX)
        self.assertIn("match=False", self.certificates(rotated))

    def test_nothing_printed(self):
        self.assertEqual(self.certificates("DOES NOT VERIFY\n"), ["count=0", "match=False"])

    def build(self, keystore, *extra):
        return subprocess.run([PWSH, "-NoProfile", "-File", str(BUILD), "-Keystore", str(keystore), *extra], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=120)

    def test_key_inside_a_repository(self):
        r = self.build(R / "README.md")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("inside the git work tree", r.stderr + r.stdout)

    def test_needs_a_console(self):
        with tempfile.TemporaryDirectory() as d:
            key = Path(d) / "thornpukit.p12"
            key.write_bytes(b"")
            r = self.build(key)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("console window", r.stderr + r.stdout)

    def test_missing_key_and_bad_alias(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.build(Path(d) / "absent.p12")
            self.assertNotEqual(r.returncode, 0)
            key = Path(d) / "thornpukit.p12"
            key.write_bytes(b"")
            r = self.build(key, "-KeyAlias", "Kit Key")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("KeyAlias", r.stderr + r.stdout)


if __name__ == "__main__":
    unittest.main()
