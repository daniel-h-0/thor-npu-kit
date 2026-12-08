# SPDX-License-Identifier: GPL-3.0-or-later
"""This device's capability query (app/native/dspinfo.c) on a PC: built as a command-line tool with -DDSPINFO_MAIN and run against stand-in
FastRPC libraries (tests/fake_dspinfo_rpc.c): the Thor's own answers, every question refused, a library without the entry point, and no
library at all. The app reads the same lines (DspInfo.java, tested in app/test). Never contacts a device."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINE = re.compile(r"^attr (\d+) ([A-Z_0-9]+): rc (-?\d+) value (\d+) us (\d+)$")
ASKED = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14]


@unittest.skipUnless(shutil.which("cc") and os.name == "posix", "no C compiler here, or not Linux")
class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = cls.tmp.name
        cls.exe = os.path.join(t, "dspinfo")
        subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-DDSPINFO_MAIN", "app/native/dspinfo.c", "-ldl", "-o", cls.exe],
                       cwd=ROOT, check=True)
        cls.lib = {}
        for mode in ("THOR", "REFUSE", "NOSYM"):
            cls.lib[mode] = os.path.join(t, f"libfake_{mode.lower()}.so")
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", f"-DFAKE_{mode}", "tests/fake_dspinfo_rpc.c",
                            "-o", cls.lib[mode]], cwd=ROOT, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_probe(self, lib, domain=None):
        args = [self.exe, lib] + ([str(domain)] if domain is not None else [])
        return subprocess.run(args, capture_output=True, text=True, timeout=30)

    def attrs(self, out):
        rows = [LINE.match(l) for l in out.splitlines() if l.startswith("attr ")]
        self.assertTrue(all(rows), out)
        return {int(m[1]): (m[2], int(m[3]), int(m[4])) for m in rows}

    def test_thor_answers(self):
        r = self.run_probe(self.lib["THOR"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], f"library {self.lib['THOR']}: loaded")
        self.assertEqual(lines[1], "symbol remote_handle_control: found")
        a = self.attrs(r.stdout)
        self.assertEqual(sorted(a), ASKED)
        self.assertEqual(a[6], ("ARCH_VER", 0, 0x1008C73))
        self.assertEqual(a[4], ("VTCM_PAGE", 0, 0x800000))
        self.assertEqual(a[3], ("HVX_SUPPORT_128B", 0, 4))
        self.assertEqual(a[0], ("DOMAIN_SUPPORT", 0, 0))
        # refused from 11 up, and a refused answer's value is reported as 0
        self.assertEqual(a[11], ("MCID_MULTICAST", 14, 0))
        self.assertEqual(a[14], ("DSP_IMAGE_CONFIG", 14, 0))

    def test_compute_dsp_is_the_default_domain(self):
        # the stand-in answers only for domain 3; asked for another, it refuses everything
        self.assertEqual(self.attrs(self.run_probe(self.lib["THOR"]).stdout)[1][1], 0)
        other = self.attrs(self.run_probe(self.lib["THOR"], 0).stdout)
        self.assertTrue(all(rc == 39 for _, rc, _ in other.values()), other)

    def test_every_question_refused(self):
        r = self.run_probe(self.lib["REFUSE"])
        self.assertEqual(r.returncode, 0)   # (the library and its entry point were found: each answer has its own rc)
        a = self.attrs(r.stdout)
        self.assertEqual(sorted(a), ASKED)
        self.assertTrue(all(rc == -2147482618 and v == 0 for _, rc, v in a.values()), a)

    def test_library_without_the_entry_point(self):
        r = self.run_probe(self.lib["NOSYM"])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines(), [f"library {self.lib['NOSYM']}: loaded", "symbol remote_handle_control: missing"])

    def test_no_library(self):
        missing = os.path.join(self.tmp.name, "libnot_there.so")
        r = self.run_probe(missing)
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"library {missing}: not loaded: "), lines)


class Source(unittest.TestCase):
    """Read without building: the probe only reads, and runs only in its own process."""

    def setUp(self):
        self.c = (ROOT / "app" / "native" / "dspinfo.c").read_text(encoding="utf-8")
        self.app = ROOT / "app" / "java" / "thornpu" / "app"

    def test_only_the_capability_query(self):
        # request 2 (DSPRPC_GET_DSP_INFO) and nothing else: no handle or session of ours, nothing loaded onto the DSP, no other request
        # (the library and the kernel may still call the DSP to answer it: hence the gate in probeBlocked, tested below)
        self.assertIn("enum { DSPRPC_GET_DSP_INFO = 2 };", self.c)
        self.assertEqual(re.findall(r"control\(([A-Z_]+),", self.c), ["DSPRPC_GET_DSP_INFO"])
        for word in ("remote_handle_open", "remote_handle64_open", "remote_session_control", "rpcmem", "ioctl"):
            self.assertNotIn(word, self.c)
        self.assertIsNone(re.search(r"(?<![a-z])f?open\(", self.c))   # (dlopen is the one open)
        self.assertEqual(re.findall(r'dlsym\(h, "([^"]+)"\)', self.c), ["remote_handle_control"])

    def test_loaded_only_in_the_probe_process(self):
        manifest = (ROOT / "app" / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertRegex(manifest, r'android:name="\.ProbeService"\s+android:exported="false"\s+android:process=":probe"')
        self.assertRegex(manifest, r'<uses-native-library\s+android:name="libcdsprpc\.so"\s+android:required="false"\s*/>')
        for f in self.app.glob("*.java"):
            text = f.read_text(encoding="utf-8")
            with self.subTest(file=f.name):
                declared = re.findall(r"\bnative\s+(?:String|int|long|void|boolean|byte\[\]|int\[\])\s+\w+\(", text)
                if f.name == "ProbeService.java":
                    self.assertEqual(text.count('System.loadLibrary("thornpu_probe")'), 1)
                    self.assertEqual(text.count('System.loadLibrary("thornpu_qnn")'), 1)
                    self.assertEqual(declared, ["native String dspInfo(", "native String qnnCheck("])
                else:
                    self.assertNotIn("loadLibrary", text)
                    self.assertNotIn("dspInfo(", text)
                    self.assertNotIn("qnnCheck(", text)
                    self.assertEqual(declared, [])

    def test_the_thor_is_asked_only_while_its_npu_is_on(self):
        main = (self.app / "MainActivity.java").read_text(encoding="utf-8")
        at = main.index("public String probeBlocked()")
        body = main[at:main.index("public void shareDevice", at)]
        order = [body.index(s) for s in ("if (!thor)", "if (!statusRead)", "if (!rootOk())", "if (!npuOn())", "running != null || demoOn")]
        self.assertEqual(order, sorted(order))
        view = (self.app / "DeviceView.java").read_text(encoding="utf-8")
        ask = view[view.index("private void ask(Context c)"):]
        self.assertIn("if (busy() || host.probeBlocked() != null) {", ask[:200])
        check = view[view.index("private void check(Context c)"):]
        self.assertIn("if (busy() || host.qnnBlocked() != null) {", check[:200])
        # QNN's check: the Thor only, a build with QNN, then everything Ask the DSP needs (the NPU on, nothing at work)
        at = main.index("public String qnnBlocked()")
        q = main[at:main.index("public void deviceBusy", at)]
        order = [q.index(s) for s in ("if (!thor)", "if (!BuildInfo.QNN)", "return probeBlocked();")]
        self.assertEqual(order, sorted(order))

    def test_other_ayn_devices_are_not_asked(self):
        # off the Thor the only refusal is another AYN device's (Device.isOtherAyn, DeviceTest); every other maker is asked on a tap
        main = (self.app / "MainActivity.java").read_text(encoding="utf-8")
        at = main.index("public String probeBlocked()")
        off = main[main.index("if (!thor) {", at):main.index("if (!statusRead)", at)]
        self.assertRegex(off, r"return Device\.isOtherAyn\(Build\.MANUFACTURER, Build\.MODEL\)\s*\?\s*\"Not asked on AYN devices other than the Thor\.")
        self.assertRegex(off, r":\s*null;\s*\}\s*$")
        self.assertEqual(off.count("return"), 1)
        # the unknown is said on the tab, to everyone
        view = (self.app / "DeviceView.java").read_text(encoding="utf-8")
        self.assertIn('"Not known: whether asking is safe while the compute DSP is switched off.', view)

    def test_the_thor_case_is_the_thors_own_lines(self):
        # DspInfoTest's Thor case is the probe's lines from the 0.5.0 tab on the Thor (2026-12-07), as kept in the fixture
        test = (ROOT / "app" / "test" / "thornpu" / "app" / "DspInfoTest.java").read_text(encoding="utf-8")
        block = test[test.index("static final String THOR ="):]
        block = block[:block.index(";\n")]
        thor = "".join(s.encode().decode("unicode_escape") for s in re.findall(r'"((?:[^"\\]|\\.)*)"', block))
        fixture = (ROOT / "app" / "test" / "fixtures" / "dspinfo-thor.txt").read_text(encoding="utf-8")
        self.assertEqual(thor, fixture)


if __name__ == "__main__":
    unittest.main()
