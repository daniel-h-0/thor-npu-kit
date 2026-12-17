# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the packed shell logic against disposable host files. Never contact a device."""
import base64
import hashlib
import io
import re
import struct
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from test_menu_safe import menu_safe, sh

# The Android paths a packed script reads and writes, moved into the disposable folder (".": a relative path); its own descriptors stay real
ANDROID = re.compile(r"(?<![\w.])/(?:sys|proc(?!/\$\$/)|vendor|vendor_dlkm|data|sdcard)/")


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
        for setup, expected in [(":", "eligible"), ("model='Odin2 Portal'", "eligible"), ("processor=running", "running"),
                                ("processor=offline; dt=ok; modules=no; fits=unknown", "offline"),
                                ("dt=ok", "unknown"), ("dt=disabled", "unknown"), ("node=", "blocked"),
                                ("ambiguous=yes", "unknown"), ("security=Enforcing", "blocked"),
                                ("fits=unknown", "unknown"), ("modules=unknown", "unknown"),
                                ("fits=no", "blocked"), ("compat=other", "blocked"), ("modules=no", "blocked"),
                                ("processor=crashed", "unknown"), ("kernel=5.15.0-android13-80", "blocked"),
                                # not a supported AYN handheld: first, whatever else is found (a phone whose NPU runs, another AYN model,
                                # mis-spaced Portal string, an unread property, an ambiguous entry)
                                ("maker=samsung; model=SM-S911B; processor=running", "not-thor"), ("model='AYN Odin2'", "not-thor"),
                                ("model='Odin 2 Portal'", "not-thor"), ("model='AYN Odin 2 Portal'", "not-thor"),
                                ("maker=", "not-thor"), ("model=", "not-thor"), ("maker=ayn", "not-thor"),
                                ("maker=samsung; ambiguous=yes", "not-thor"), ("model='AYN Thor '", "not-thor"), ("model='Odin2 Portal '", "not-thor")]:
            with self.subTest(setup=setup):
                r = self.shell(common + defaults + setup + '\ndecide\necho "$result"\n')
                self.assertEqual(r.stdout.strip(), expected, r.stderr)

    def test_packed_check_reads_runtime_state_separately(self):
        # Keep *all* Android paths in the disposable directory. Fake only Android commands and CRC lookup.
        name = "thor-npu-check"
        code = menu_safe.unwrap(menu_safe.wrap(name, menu_safe.source(name)))
        code = code.replace('here=$(cd "$(dirname "$0")" && pwd)', 'here=.')
        code = ANDROID.sub(r".\g<0>", code)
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

    def packed_run(self, name, maker, model, getprop=None):
        """The packed script as the launcher runs it, with its Android paths in the disposable folder (the step's /dev lock too) and the
        maker and model faked (or getprop itself); sys.boot_completed reads 0, so a Thor's switch-on stops right after its gate. Returns
        the run and the files the run left."""
        code = menu_safe.unwrap(menu_safe.wrap(name, menu_safe.source(name)))
        code = code.replace('here=$(cd "$(dirname "$0")" && pwd)', 'here=.').replace("/dev/thor-npu-", "./dev/thor-npu-")
        code = ANDROID.sub(r".\g<0>", code)
        getprop = getprop or f"""getprop() {{ case "$1" in ro.product.manufacturer) echo '{maker}' ;; ro.product.model) echo '{model}' ;;
sys.boot_completed) echo 0 ;; esac; }}"""
        fakes = f"""id() {{ echo 0; }}
{getprop}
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
        for name, said, code in [("thor-npu-check", "RESULT: not-thor: this is not an AYN Thor or Odin2 Portal ({maker}, {model}): nothing was written or changed", 0),
                                 ("thor-npu-on", "NOT ON: this is not an AYN Thor or Odin2 Portal: nothing was done", 1),
                                 ("thor-npu-test", "ANSWER: not tested: this is not an AYN Thor or Odin2 Portal: nothing was done", 1)]:
            for maker, model in [("samsung", "SM-S911B"), ("AYN", "AYN Odin2"), ("AYN", "Odin 2 Portal"), ("", ""), ("AYN Thor", "AYN Thor"), ("ayn", "AYN Thor"), ("ayn", "Odin2 Portal")]:
                with self.subTest(script=name, maker=maker, model=model):
                    r, left = self.packed_run(name, maker, model)
                    self.assertEqual(r.returncode, code, r)
                    self.assertEqual(r.stdout, said.format(maker=maker, model=model) + "\n", r)   # (the reason itself, alone on its line)
                    self.assertEqual(left, [], "files written off the Thor")

    def test_garbled_identity_values_are_not_a_thor(self):
        # what the two properties could read on another or a damaged firmware: a near miss in spacing, case or model, two lines, a tab,
        # nothing at all, a line ending in a carriage return, getprop missing. Each is not a supported model, in every script. (printf formats, so that
        # no control character sits in the script's text)
        cases = [(r"AYN \n", r"AYN Thor\n"), (r" AYN\n", r"AYN Thor\n"), (r"AYN\n", r"AYN  Thor\n"), (r"AYN\n", r"AYN Thor \n"),
                 (r"AYN\n", r"AYN Thor Lite\n"), (r"AYN\n", r"ayn thor\n"), (r"AYN\nAYN\n", r"AYN Thor\n"), (r"AYN\n", r"AYN Thor\nAYN Thor\n"),
                 (r"AYN\n", r"AYN\tThor\n"), (r"AYN\n", r"Odin2  Portal\n"), (r"AYN\n", r"Odin2 Portal \n"), (r"AYN\n", r"odin2 portal\n"),
                 ("", ""), (r"AYN\r\n", r"AYN Thor\n"), (r"AYN\n", r"AYN Thor\r\n"), (r"AYN\n", r"Odin2 Portal\r\n"), (None, None)]
        # (Git for Windows' sh drops a carriage return before the newline that $(...) strips; Android's shell, dash and bash keep it)
        strips_cr = self.shell("x=$(printf 'A\\r\\n'); echo ${#x}\n").stdout.strip() == "1"
        for name, said, code in [("thor-npu-check", None, 0), ("thor-npu-on", "NOT ON: this is not an AYN Thor or Odin2 Portal: nothing was done\n", 1),
                                 ("thor-npu-test", "ANSWER: not tested: this is not an AYN Thor or Odin2 Portal: nothing was done\n", 1)]:
            for maker, model in cases:
                with self.subTest(script=name, maker=maker, model=model):
                    if strips_cr and "\\r" in (maker or "") + (model or ""):
                        self.skipTest("this host's sh drops the carriage return")
                    self.setUp()
                    getprop = ("getprop() { return 127; }" if maker is None else
                               f"getprop() {{ case \"$1\" in ro.product.manufacturer) printf '{maker}' ;; ro.product.model) printf '{model}' ;; "
                               "sys.boot_completed) echo 0 ;; esac; }")
                    r, left = self.packed_run(name, "", "", getprop)
                    self.assertEqual(r.returncode, code, r)
                    if said:
                        self.assertEqual(r.stdout, said, r)
                    else:   # (the check quotes what it read, line breaks and all: its first line is the answer)
                        self.assertTrue(r.stdout.startswith("RESULT: not-thor: this is not an AYN Thor or Odin2 Portal ("), r)
                        self.assertTrue(r.stdout.endswith("): nothing was written or changed\n"), r)
                    self.assertEqual(left, [], "files written off the Thor")

    def test_switch_on_and_self_test_pass_the_identity_on_a_thor(self):
        # the control: supported AYN handhelds get past the identity check to the steps' own next stops, with their lock and report
        for model in ("AYN Thor", "Odin2 Portal"):
            with self.subTest(model=model):
                self.setUp()
                r, left = self.packed_run("thor-npu-on", "AYN", model)
                self.assertEqual(r.returncode, 1, r)
                self.assertIn("NOT ON: Android is still starting", r.stdout)
                self.assertEqual(left, ["thor-npu-on.txt"])   # (the lock went with the trap)
                self.setUp()
                r, left = self.packed_run("thor-npu-test", "AYN", model)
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

    @staticmethod
    def versions(entries):
        """Entries of a module's __versions section as the vendor's 64-bit modules carry them: an 8-byte checksum (little-endian, as on the
        Thor and on this host), then the function's name in 56 zero-padded bytes."""
        return b"".join(struct.pack("<Q", crc) + name.encode() + b"\0" * (56 - len(name)) for name, crc in entries)

    def test_kcrc_reads_only_a_real_versions_entry(self):
        # the real kcrc (scripts/preflight.sh) on two made-up module files: a name in a string table, a longer name it begins, a zero
        # checksum, a high word that is not zero and a name too near the file's start are each passed over
        src = menu_safe.source("thor-npu-check")
        kcrc = src[src.index("kcrc() {"):src.index("\n}\n", src.index("kcrc() {")) + 3]
        a = self.d / "vendor_dlkm" / "lib" / "modules" / "qcom_a.ko"
        b = self.d / "vendor" / "lib" / "modules" / "qcom_b.ko"
        for f in (a, b):
            f.parent.mkdir(parents=True)
        a.write_bytes(b"\x7fELF" + b"\x01" * 12 + b"_printk\0of_find_property\0" + self.versions(
            [("_printk_deferred", 0x11111111), ("_printk", 0x92997ed8), ("of_find_property", 0), ("module_layout", 0x0222dd63 | 1 << 32)]))
        b.write_bytes(b"of_find_property\0" + self.versions([("of_find_property", 0xba82ac8f)]))
        for name, crc in [("_printk", "92997ed8"), ("_printk_deferred", "11111111"), ("of_find_property", "ba82ac8f"), ("module_layout", ""),
                          ("of_platform_device_create", "")]:
            with self.subTest(name=name):
                r = self.shell(ANDROID.sub(r".\g<0>", kcrc) + f"kcrc {name}\n")
                self.assertEqual((r.stdout.strip(), r.stderr), (crc, ""))

    KO = b"not a real module\n"
    BOOT = "9c42260a"
    WRITER = ("[   65.305380] init: Service 'exec 23 (/vendor/bin/init.qti.write.sh /sys/kernel/boot_cdsp/boot 1)' "
              "(pid 1236) exited with status 1 oneshot service took 60.705002 seconds in background")

    def test_writer_evidence(self):
        # Both the app and the packed shell use this exact helper. Only the loader switch path is a host fixture.
        loader = (Path(__file__).resolve().parents[1] / "scripts/loader.sh").read_text(encoding="utf-8")
        code = loader.replace("loader=/sys/", "loader=./sys/")
        code += r"""
getprop() {
  case "$1" in
    ro.product.model) echo "$model" ;;
    ro.build.display.id) echo "$firmware" ;;
    sys.boot_completed) echo 1 ;;
    sys.boot.reason) echo reboot,userrequested ;;
  esac
}
pgrep() { return 1; }
dmesg() { cat ring; return "$read_status"; }
model='AYN Thor'
firmware=Thor_V1.0.0.377_20260206_165408_user
read_status=0
"""
        line = self.WRITER
        for log, change, ok in [
                ("before\n" + line + "\nafter", "", True),
                (line.replace("65.305380", "65.22772"), "", True),
                ("", "", False), (line, "read_status=1", False),
                (line + "\n" + line, "", False), (line + "\n" + line.replace("status 1", "status 0"), "", False),
                (line.replace("status 1", "status 0"), "", False),
                (line.replace("65.305380", "165.305380"), "", False),
                (line.replace("60.705002", "0.705002"), "", False),
                (line.replace("boot_cdsp", "boot_adsp"), "", False),
                (line.replace("/vendor/bin", "/other/bin"), "", False),
                ("unexpected " + line, "", False), (line, "model='Odin2 Portal'", False),
                (line, "firmware=unknown", False),
                (line, "mkdir -p sys/kernel/boot_cdsp; touch sys/kernel/boot_cdsp/boot", False)]:
            with self.subTest(log=log, change=change):
                (self.d / "ring").write_bytes((log + "\n").encode())
                result = self.shell(code + change + "\nwriter_finished\n")
                self.assertEqual(result.returncode, 0 if ok else 1, result)
                self.assertEqual(result.stdout + result.stderr, "")

    def switch_on(self, setup=None, env="", crcs=None, payload=None, automatic=False):
        """The packed switch-on run whole, as the launcher runs it (sh -c <script> <packed file>), on a stock Thor's files: past
        boot_completed, the loader's wait and the start-up delay, the preflight with the real kcrc on the vendor's module files, the
        payload's check, crash-dump mode, the module load and the start. Only commands are faked: insmod makes the NPU's processor appear,
        stopped, and a second's wait lets a start asked for complete, as the kernel would. setup(write) changes the files first; env sets
        the fakes' switches. Returns the run, the files left (the faked processor's aside) and the state after."""
        name = "thor-npu-on"
        text = menu_safe.source(name).replace("@SHA@", hashlib.sha256(self.KO).hexdigest())
        b = base64.b64encode(self.KO if payload is None else payload).decode()
        packed = menu_safe.wrap(name, text, "".join(f"#KO {b[i:i + 100]}\n" for i in range(0, len(b), 100)))
        folder = "data/user/0/kit/files/boot-run/" if automatic else ""
        (self.d / folder).mkdir(parents=True, exist_ok=True)
        (self.d / folder / "packed.sh").write_bytes(packed.encode())
        # Remap filesystem accesses, but preserve the literal vendor command matched in the kernel log.
        body = menu_safe.unwrap(packed).replace("/dev/thor-npu-", "./dev/thor-npu-")
        code = "".join(line if line.startswith('  writer="') else ANDROID.sub(r".\g<0>", line)
                       for line in body.splitlines(keepends=True)).replace("./data/user/0/", "*/data/user/0/")
        fakes = """id() { echo 0; }
getprop() { case "$1" in ro.product.manufacturer) echo AYN ;; ro.product.model) echo 'AYN Thor' ;; sys.boot_completed) echo 1 ;;
ro.build.display.id) echo Thor_V1.0.0.377_20260206_165408_user ;;
sys.boot.reason) echo "${REASON-reboot}" ;; esac; }
uname() { echo 5.15.123-android13-8-gabc; }
getenforce() { echo "${SEL-Permissive}"; }
chown() { :; }
chmod() { :; }
sync() { :; }
dmesg() { cat ring; }
pgrep() {
  if [ -f processes ]; then
    [ "$1" = -f ] && [ "$#" = 2 ] || return 2
    grep -E -e "$2" processes
  else
    return "${PGREP-1}"
  fi
}
sleep() { for s in ./sys/class/remoteproc/remoteproc*/state; do [ "$(cat "$s" 2>/dev/null)" = start ] && [ -z "$STUCK" ] && echo running > "$s"; done; :; }
insmod() {
  echo "$1 $(sha256sum "$1" | cut -c1-64)" > insmod-called
  [ -z "$REFUSE" ] || { echo "$REFUSE"; return 1; }
  [ -z "$NOTAKE" ] || return 0
  p=./sys/class/remoteproc/remoteproc3; mkdir -p $p
  echo 32300000.remoteproc-cdsp > $p/name; echo offline > $p/state; echo disabled > $p/recovery
}
"""

        def write(path, value):
            f = self.d / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(value if isinstance(value, bytes) else value.encode())

        for d in ("dev", "data/local", "data/media/0/Download", "sdcard/Download"):
            (self.d / d).mkdir(parents=True, exist_ok=True)
        node = "proc/device-tree/soc/remoteproc-cdsp@32300000/"
        write(node + "compatible", "qcom,kalama-cdsp-pas\0")
        write(node + "status", "no\0")
        write("vendor/firmware/cdsp.mdt", "")
        write("proc/sys/kernel/modules_disabled", "0\n")
        write("proc/sys/kernel/random/boot_id", self.BOOT + "-1111-2222-3333-444444444444\n")
        write("proc/uptime", "500.12 900.00\n")
        names = ("of_find_node_opts_by_path", "of_find_property", "of_platform_device_create", "_printk")
        write("proc/kallsyms", "".join(f"0 r __ksymtab_{s}\n" for s in names))
        write("sys/module/qcom_dload_mode/parameters/download_mode", "1\n")
        # the checksums the unlock was built with, as the vendor's own module carries this kernel's
        built = dict((e.split(":")[0], int(e.split(":")[1], 16)) for e in re.search(r"for e in ([\w: ]+); do", text).group(1).split())
        if crcs != {}:
            write("vendor_dlkm/lib/modules/qcom_a.ko", b"\x7fELF" + b"\x01" * 12 + self.versions({**built, **(crcs or {})}.items()))
        if setup:
            setup(write)
        # (sourced by a short sh -c, so that $0 is the packed file, as the launcher has it, and no long argument meets Windows quoting)
        (self.d / "run.sh").write_bytes((env + "\n" + fakes + code).encode())
        before = set(self.d.rglob("*"))
        r = subprocess.run([sh(), "-c", ". ./run.sh", folder + "packed.sh"], cwd=self.d, text=True, capture_output=True, timeout=120)
        left = sorted(p.relative_to(self.d).as_posix() for p in self.d.rglob("*") if p not in before and p.is_file()
                      and p.parts[len(self.d.parts)] != "sys" and p.name != "insmod-called")

        def read(path):
            f = self.d / path
            return f.read_text().strip() if f.is_file() else None

        q = "sys/class/remoteproc/remoteproc3/"
        report = read(folder + "thor-npu-on.txt")
        self.assertEqual(r.stdout.strip(), report, "the report holds what was said")
        self.assertEqual(list((self.d / "dev").iterdir()), [], "the lock went with the trap")
        return r, left, {"insmod": read("insmod-called"), "dump": read("sys/module/qcom_dload_mode/parameters/download_mode"),
                         "state": read(q + "state"), "recovery": read(q + "recovery"), "started": read("data/local/thor-npu/started")}

    def test_early_start_needs_current_writer_timeout_and_automatic_context(self):
        def at(up, log):
            def setup(write):
                write("proc/uptime", f"{up}.05 100.0\n")
                write("ring", log + "\n")
            return setup

        for up, log, auto, pgrep, success in [
                (75, self.WRITER, True, 1, True), (74, self.WRITER, True, 1, False),
                (90, self.WRITER, False, 1, False), (90, "", True, 1, False),
                (90, self.WRITER, True, 0, False), (90, self.WRITER, True, 2, False),
                (120, "", True, 1, True), (120, "", True, 0, False)]:
            with self.subTest(up=up, auto=auto, pgrep=pgrep, evidence=bool(log)):
                self.setUp()
                r, _, s = self.switch_on(at(up, log), f"REASON=reboot,shell; PGREP={pgrep}", automatic=auto)
                self.assertEqual(r.returncode, 0 if success else 1, r)
                if success:
                    self.assertEqual((s["state"], s["recovery"], s["started"]), ("running", "enabled", self.BOOT))
                else:
                    self.assertEqual((s["insmod"], s["state"], s["started"], s["dump"]), (None, None, None, "1"))

    def test_automatic_start_alongside_ayn_ram_script(self):
        # Model the 9.2 Plus hook and process list, without downloading or running third-party code.
        ram = "sh /data/local/tmp/dropcache_body.sh plus"
        files = {"data/boot_start.sh": ram + " > /dev/null 2>&1 &\n",
                 "data/local/tmp/dropcache.lock/pid": "4321\n",
                 "data/local/tmp/dropcache.conf": "APPS=com.droiddeck.launcher\nAUTOSTART=on\n"}
        writer = "/vendor/bin/init.qti.write.sh /sys/kernel/boot_cdsp/boot 1\n"
        for up, live in [(75, False), (120, False), (120, True)]:
            with self.subTest(uptime=up, live_writer=live):
                self.setUp()

                def setup(write):
                    for path, data in files.items():
                        write(path, data)
                    write("proc/uptime", f"{up}.05 100.0\n")
                    write("ring", self.WRITER + "\n")
                    write("processes", ram + "\naynramscript_status\n" + (writer if live else ""))

                r, _, s = self.switch_on(setup, "REASON=reboot,userrequested", automatic=True)
                self.assertEqual(r.returncode, 1 if live else 0, r)
                if live:
                    self.assertIsNone(s["insmod"])
                    self.assertIsNone(s["started"])
                else:
                    self.assertEqual((s["state"], s["recovery"], s["started"]), ("running", "enabled", self.BOOT))
                for path, data in files.items():
                    self.assertEqual((self.d / path).read_bytes(), data.encode())

    def test_switch_on_starts_a_stock_thors_npu(self):
        r, left, s = self.switch_on()
        self.assertEqual((r.returncode, r.stdout.split("\n")[0]), (0, "ON: the NPU is on until the next restart."), r)
        self.assertEqual(s["insmod"], "./data/local/thor-npu/thor_npu.ko " + hashlib.sha256(self.KO).hexdigest())
        # (crash-dump mode stays off until the next restart: docs/FINDINGS.md)
        self.assertEqual(s, {**s, "dump": "0", "state": "running", "recovery": "enabled", "started": self.BOOT})
        self.assertEqual(left, ["data/local/thor-npu/started", "data/local/thor-npu/thor_npu.ko", "thor-npu-on.txt"])

    def test_switch_on_stops_where_it_should(self):
        def processor(state):
            def setup(write):
                write("sys/class/remoteproc/remoteproc3/name", "32300000.remoteproc-cdsp\n")
                write("sys/class/remoteproc/remoteproc3/state", state + "\n")
                write("sys/class/remoteproc/remoteproc3/recovery", "disabled\n")
                write("proc/device-tree/soc/remoteproc-cdsp@32300000/status", "ok\0")
            return setup

        refused = "insmod: ERROR: could not insert module: Exec format error"
        for case, kw, said, rc, insmod, dump in [
                ("already on", dict(setup=processor("running")), "ON: the NPU was on already", 0, False, "1"),
                ("Force SELinux", dict(env="SEL=Enforcing"), "NOT ON: Force SELinux is on in Thor settings: the unlock needs it off", 1, False, "1"),
                ("another kernel interface", dict(crcs={"_printk": 0x12345678}), "NOT ON: this firmware's kernel interface is not the one the "
                 "unlock was built for (it would need a new build)", 1, False, "1"),
                ("no vendor modules", dict(crcs={}), "NOT ON: whether the unlock fits this firmware could not be read: this needs a look first",
                 1, False, "1"),
                ("a damaged file", dict(payload=b"not a real modulf\n"), "NOT ON: this file is incomplete: download it again", 1, False, "1"),
                ("module refused", dict(env=f"REFUSE='{refused}'"), "NOT ON: module load failed: " + refused, 1, True, "1"),
                ("no processor after the load", dict(env="NOTAKE=1"), "NOT ON: the kernel did not take it: (restart before trying again)", 1,
                 True, "1"),
                # (a start was asked for: crash-dump mode stays off)
                ("the start never completes", dict(env="STUCK=1"), "NOT ON: the NPU's processor did not start (start)", 1, True, "0")]:
            with self.subTest(case=case):
                self.setUp()
                r, _, s = self.switch_on(**kw)
                self.assertEqual((r.returncode, r.stdout), (rc, said + "\n"), r)
                self.assertEqual((s["insmod"] is not None, s["dump"]), (insmod, dump))
        # stopped, with its entry made ok (the module loaded in this boot, a start not yet made): started with no second load
        self.setUp()
        r, left, s = self.switch_on(processor("offline"))
        self.assertEqual((r.returncode, r.stdout.split("\n")[0], s["insmod"]), (0, "ON: the NPU is on until the next restart.", None), r)
        self.assertEqual(s, {**s, "dump": "0", "state": "running", "recovery": "enabled", "started": self.BOOT})
        self.assertNotIn("data/local/thor-npu/thor_npu.ko", left)

    def test_switch_on_after_a_restart_nobody_asked_for(self):
        def earlier(write):
            write("data/local/thor-npu/started", "deadbeef\n")
        # the restarts this ROM records as asked for go straight on
        for reason in ("reboot,userrequested", "reboot,shell"):
            with self.subTest(reason=reason):
                self.setUp()
                r, _, s = self.switch_on(earlier, f"REASON={reason}")
                self.assertEqual((r.returncode, s["started"]), (0, self.BOOT), r)
        # any other: said once, with nothing done; the next run goes on
        self.setUp()
        r, _, s = self.switch_on(earlier)
        self.assertEqual((r.returncode, r.stdout), (1, "NOT ON: the Thor restarted by itself after the NPU was last switched on. To try all "
                                                       "the same, run this once more\n"), r)
        self.assertEqual((s["insmod"], s["dump"], s["started"]), (None, "1", "deadbeef"))
        self.assertEqual((self.d / "data/local/thor-npu/warned").read_text().strip(), self.BOOT)
        r, _, s = self.switch_on()
        self.assertEqual((r.returncode, r.stdout.split("\n")[0], s["started"]), (0, "ON: the NPU is on until the next restart.", self.BOOT), r)
