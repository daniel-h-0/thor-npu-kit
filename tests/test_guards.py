"""Run the packed shell logic against disposable host files. Never contact a device."""
import base64
import hashlib
import io
import re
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
        # identity.sh and preflight.sh as packed into the check (not the identity gate between them, which reads and writes)
        src = menu_safe.source("thor-npu-check")
        common = src[src.index("prop()"):src.index("# (not an AYN Thor")] + src[src.index("val() {"):src.index("report() {")]
        defaults = """ambiguous=no; maker=AYN; model='AYN Thor'; kernel=5.15.123-android13-8-g1234
node=remoteproc-cdsp@32300000; compat=qcom,kalama-cdsp-pas; dt=no; processor=absent
fw=found; security=Permissive; fits=yes; modules=yes; miss=
"""
        for setup, expected in [(":", "eligible"), ("processor=running", "running"),
                                ("processor=offline; dt=ok; modules=no; fits=unknown", "offline"),
                                ("dt=ok", "unknown"), ("dt=disabled", "unknown"), ("node=", "blocked"),
                                ("ambiguous=yes", "unknown"), ("security=Enforcing", "blocked"),
                                ("fits=unknown", "unknown"), ("modules=unknown", "unknown"),
                                ("fits=no", "blocked"), ("compat=other", "blocked"), ("modules=no", "blocked"),
                                ("processor=crashed", "unknown"), ("kernel=5.15.0-android13-80", "blocked"),
                                # not an AYN Thor: first, whatever else is found (a phone whose NPU runs, another AYN model, an unread
                                # property, an ambiguous entry)
                                ("maker=samsung; model=SM-S911B; processor=running", "not-thor"), ("model='AYN Odin2'", "not-thor"),
                                ("maker=", "not-thor"), ("model=", "not-thor"), ("maker=ayn", "not-thor"),
                                ("maker=samsung; ambiguous=yes", "not-thor"), ("model='AYN Thor '", "not-thor")]:
            with self.subTest(setup=setup):
                r = self.shell(common + defaults + setup + '\ndecide\necho "$result"\n')
                self.assertEqual(r.stdout.strip(), expected, r.stderr)

    def test_packed_check_reads_runtime_state_separately(self):
        # Keep *all* Android paths in the disposable directory. Fake only Android commands and CRC lookup.
        name = "thor-npu-check"
        code = menu_safe.unwrap(menu_safe.wrap(name, menu_safe.source(name)))
        code = code.replace('here=$(cd "$(dirname "$0")" && pwd)', 'here=.')
        code = re.sub(r"(?<![\w.])/(?:sys|proc(?!/\$\$/)|vendor|vendor_dlkm|data|sdcard)/", r".\g<0>", code)
        code = code.replace("kcrc() {", "unused_crc() {")
        code = """id() { echo 0; }
getprop() { case "$1" in ro.product.manufacturer) echo "${MAKER-AYN}" ;; ro.product.model) echo "${MODEL-AYN Thor}" ;; *) echo 'AYN Thor' ;; esac; }
uname() { echo 5.15.123-android13-8-gabc; }
getenforce() { echo Permissive; }
kcrc() { echo "${e#*:}"; }
chown() { :; }
chmod() { :; }
""" + code

        def write(path, value):
            f = self.d / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(value.encode())

        node = "proc/device-tree/soc/remoteproc-cdsp@32300000/"
        remote = "sys/class/remoteproc/remoteproc1/"
        write(node + "compatible", "qcom,kalama-cdsp-pas\0")
        write(node + "status", "no\0")
        write("vendor/firmware/cdsp.mdt", "")
        write("proc/sys/kernel/modules_disabled", "0\n")
        names = ("of_find_node_opts_by_path", "of_find_property", "of_platform_device_create", "_printk")
        write("proc/kallsyms", "".join(f"0 r __ksymtab_{s}\n" for s in names))
        # (off the Thor the check writes no report: test_every_script_does_nothing_off_the_thor)
        for state, dt, expected, who in [("", "no", "eligible", ""), ("running", "no", "running", ""), ("offline", "ok", "offline", "")]:
            with self.subTest(state=state, who=who):
                if state:
                    write(remote + "name", "32300000.remoteproc-cdsp\n")
                    write(remote + "state", state + "\n")
                    write(node + "status", dt + "\0")
                r = self.shell((who + "\n" if who else "") + code)
                self.assertEqual(r.returncode, 0, r)
                self.assertIn("RESULT: " + expected + "\nANSWER: ", r.stdout)
                self.assertEqual(r.stdout, (self.d / "thor-npu-check.txt").read_text())

    def packed_run(self, name, maker, model):
        """The packed script as the launcher runs it, with its Android paths in the disposable folder (the step's /dev lock too) and the
        maker and model faked; sys.boot_completed reads 0, so a Thor's switch-on stops right after its gate. Returns the run and the files
        the run left."""
        code = menu_safe.unwrap(menu_safe.wrap(name, menu_safe.source(name)))
        code = code.replace('here=$(cd "$(dirname "$0")" && pwd)', 'here=.').replace("/dev/thor-npu-", "./dev/thor-npu-")
        code = re.sub(r"(?<![\w.])/(?:sys|proc(?!/\$\$/)|vendor|vendor_dlkm|data|sdcard)/", r".\g<0>", code)
        fakes = f"""id() {{ echo 0; }}
getprop() {{ case "$1" in ro.product.manufacturer) echo '{maker}' ;; ro.product.model) echo '{model}' ;; sys.boot_completed) echo 0 ;; esac; }}
chown() {{ :; }}
chmod() {{ :; }}
insmod() {{ echo loaded > insmod-called; }}
"""
        for d in ("dev", "data/local", "data/media/0/Download", "sdcard/Download"):
            (self.d / d).mkdir(parents=True, exist_ok=True)
        before = {p for p in self.d.rglob("*")}
        r = self.shell(fakes + code)
        return r, sorted(str(p.relative_to(self.d)) for p in self.d.rglob("*") if p not in before)

    def test_every_script_does_nothing_off_the_thor(self):
        # (the check answers, so it ends 0; the other two did nothing they were asked, so 1. One line each: the root service reads one)
        for name, said, code in [("thor-npu-check", "RESULT: not-thor: this is not an AYN Thor ({maker}, {model}): nothing was written or changed", 0),
                                 ("thor-npu-on", "NOT ON: this is not an AYN Thor: nothing was done", 1),
                                 ("thor-npu-test", "ANSWER: not tested: this is not an AYN Thor: nothing was done", 1)]:
            for maker, model in [("samsung", "SM-S911B"), ("AYN", "AYN Odin2"), ("", ""), ("AYN Thor", "AYN Thor"), ("ayn", "AYN Thor")]:
                with self.subTest(script=name, maker=maker, model=model):
                    r, left = self.packed_run(name, maker, model)
                    self.assertEqual(r.returncode, code, r)
                    self.assertEqual(r.stdout, said.format(maker=maker, model=model) + "\n", r)   # (the reason itself, alone on its line)
                    self.assertEqual(left, [], "files written off the Thor")

    def test_switch_on_and_self_test_pass_the_identity_on_a_thor(self):
        # the control: AYN and "AYN Thor" get past the identity check to the steps' own next stops, with their lock and report (the
        # check's own control is test_packed_check_reads_runtime_state_separately: its report on a Thor, as before)
        r, left = self.packed_run("thor-npu-on", "AYN", "AYN Thor")
        self.assertEqual(r.returncode, 1, r)
        self.assertIn("NOT ON: Android is still starting", r.stdout)
        self.assertEqual(left, ["thor-npu-on.txt"])   # (the lock went with the trap)
        r, left = self.packed_run("thor-npu-test", "AYN", "AYN Thor")
        self.assertEqual(r.returncode, 1, r)
        self.assertIn("ANSWER: the NPU is off.", r.stdout)
        self.assertEqual(left, ["thor-npu-test.txt"])

    def test_self_test_sweeps_a_killed_tests_copy_once_its_lock_is_held(self):
        for maker, model, swept in [("AYN", "AYN Thor", True), ("samsung", "SM-S911B", False)]:
            with self.subTest(maker=maker):
                self.setUp()
                left = self.d / "data" / "local" / "thor-npu-test.AbC12345"
                left.mkdir(parents=True)
                (left / "Lossless.dll").write_bytes(b"x")
                self.packed_run("thor-npu-test", maker, model)
                self.assertEqual(left.exists(), not swept)
                if swept:   # (a second run while the first holds the lock refuses at the lock, before any sweep)
                    left.mkdir(parents=True)
                    (self.d / "dev" / "thor-npu-test").mkdir()
                    r, _ = self.packed_run("thor-npu-test", maker, model)
                    self.assertEqual(r.returncode, 1)
                    self.assertTrue(left.exists())

    def test_reports_never_follow_a_planted_link(self):
        # a link at the report's name (as the shell user could put in /data/local/tmp) is removed, never written through; an old report
        # is replaced; the new one is a plain file holding what the script said
        for name, said in [("thor-npu-check", "RESULT: "), ("thor-npu-on", "NOT ON: Android is still starting"),
                           ("thor-npu-test", "ANSWER: the NPU is off.")]:
            for planted in ("link", "file"):
                with self.subTest(script=name, planted=planted):
                    self.setUp()
                    secret, report = self.d / "secret", self.d / (name + ".txt")
                    secret.write_bytes(b"keep\n")
                    if planted == "link":
                        try:
                            report.symlink_to(secret)
                        except OSError:
                            self.skipTest("no symbolic links on this host")
                    else:
                        report.write_bytes(b"an old report\n")
                    r, left = self.packed_run(name, "AYN", "AYN Thor")
                    self.assertEqual(secret.read_bytes(), b"keep\n", r)
                    self.assertFalse(report.is_symlink())
                    self.assertIn(said, report.read_text(), r)
                    self.assertNotIn("an old report", report.read_text())
                    if name == "thor-npu-check":
                        self.assertEqual(r.stdout, report.read_text(), r)   # (the answer printed is the file's, read back through it)
                    self.assertEqual(left, [], r)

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
