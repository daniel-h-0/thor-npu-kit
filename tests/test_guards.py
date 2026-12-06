"""Run the packed shell logic against disposable host files. Never contact a device."""
import base64
import hashlib
import io
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from test_menu_safe import menu_safe, sh


@unittest.skipUnless(sh(), "POSIX shell required")
class Guards(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)

    def shell(self, code, *args):
        return subprocess.run([sh(), "-s", *args], input=code, cwd=self.d, text=True,
                              capture_output=True, timeout=15)

    def test_verdict_matrix(self):
        common = menu_safe.source("thor-npu-check").split("report() {")[0]
        common = common[common.index("prop()"):]
        defaults = """ambiguous=no; model='AYN Thor'; kernel=5.15.123-android13-8-g1234
node=remoteproc-cdsp@32300000; compat=qcom,kalama-cdsp-pas; dt=no; processor=absent
fw=found; security=Permissive; fits=yes; modules=yes; miss=
"""
        for setup, expected in [(":", "eligible"), ("processor=running", "running"),
                                ("processor=offline; dt=ok; modules=no; fits=unknown", "offline"),
                                ("dt=ok", "unknown"), ("dt=disabled", "unknown"), ("node=", "blocked"),
                                ("ambiguous=yes", "unknown"), ("security=Enforcing", "blocked"),
                                ("fits=unknown", "unknown"), ("modules=unknown", "unknown"),
                                ("fits=no", "blocked"), ("compat=other", "blocked"), ("modules=no", "blocked"),
                                ("processor=crashed", "unknown"), ("kernel=5.15.0-android13-80", "blocked")]:
            with self.subTest(setup=setup):
                r = self.shell(common + defaults + setup + '\ndecide\necho "$result"\n')
                self.assertEqual(r.stdout.strip(), expected, r.stderr)

    def test_loader_wait_does_not_match_own_script(self):
        self.assertNotIn("boot_cdsp/boot", menu_safe.source("thor-npu-on"))

    def test_activation_aborts_before_start(self):
        section = menu_safe.source("thor-npu-on").split("dump=/sys/module/qcom_dload_mode/parameters/download_mode\n")[1]
        section = section.split('echo start >')[0] + 'echo attempted > start\n'
        prefix = """dump=dump; H=.; q=.; boot=1234abcd
say() { echo "$*"; }
stop() { say "$*"; exit 1; }
insmod() { echo attempted > load; return 1; }
sync() { return 0; }
echo 1 > dump; echo offline > state
"""
        for setup in ["sync() { return 1; }; q=", "echo invalid > dump; q=",
                      "mkdir recovery", "q="]:
            with self.subTest(setup=setup):
                r = self.shell(prefix + setup + "\n" + section)
                self.assertEqual(r.returncode, 1, r)
                self.assertFalse((self.d / "start").exists())
                self.assertEqual((self.d / "load").exists(), setup == "q=")
                if setup in ("mkdir recovery", "q="):
                    self.assertEqual((self.d / "dump").read_text().strip(), "1")

    def test_only_verified_payload_is_extracted(self):
        def archive(extra=False):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for name in ["thor-npu-test", "libthorflow_skel.so"] + (["marker"] if extra else []):
                    tar.addfile(tarfile.TarInfo(name))
            return buf.getvalue()
        good = archive()
        section = menu_safe.source("thor-npu-test").split("trap 'rm -rf")[1].split("\n", 1)[1].split('if [ "$dll"')[0]
        section = section.replace('"$0"', 'input.sh').replace("@SHA@", hashlib.sha256(good).hexdigest())
        for data in [archive(True), good[:-10], good]:
            with self.subTest(length=len(data)):
                (self.d / "input.sh").write_bytes(b"#BIN " + base64.b64encode(data) + b"\n")
                r = self.shell('D=.; fail() { echo "$*"; exit 2; }\n' + section)
                self.assertEqual(r.returncode, 0 if data == good else 2, r)
                self.assertEqual((self.d / "payload.tar").exists(), data == good)
                self.assertEqual((self.d / "thor-npu-test").exists(), data == good)

    def test_native_status_survives_log_pipeline(self):
        part = menu_safe.source("thor-npu-test").split("# POSIX pipelines")[1].split("\n", 1)[1]
        part = part.split('if [ -f $D/picture.png')[0]
        for rc in (0, 1, 2, 127):
            body = part.replace('./thor-npu-test "$D" "$dll" "$D/picture.png"', f'(echo result; exit {rc})')
            r = self.shell('D=.; say() { echo "$*"; }; fail() { exit 2; }\n' + body + 'exit "$rc"\n')
            self.assertEqual(r.returncode, min(2, rc), r)
            self.assertIn("result", r.stdout)
