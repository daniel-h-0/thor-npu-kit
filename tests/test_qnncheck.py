# SPDX-License-Identifier: GPL-3.0-or-later
"""QNN in the app (0.6.0): QNN's three ARM libraries are the app's native libraries, the helper copies them only from the folder the app names
(an installed app's lib/arm64), the V73 skel stays a file of the work folder, and the in-app check (app/native/qnncheck.c) is the helper's own
upscale-check, whose lines the app's reader (QnnCheck.java) still matches. On Linux the wrapper also runs end to end on tests/fake_qnn.c."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
JAVA = APP / "java" / "thornpu" / "app"
DEMO_SH = (APP / "assets" / "demo.sh").read_text(encoding="utf-8")
BUILD = (APP / "build.ps1").read_text(encoding="utf-8")
CHECK_C = (ROOT / "demo" / "check.c").read_text(encoding="utf-8")
WRAPPER = (APP / "native" / "qnncheck.c").read_text(encoding="utf-8")
NETS = sorted(p.stem for p in (ROOT / "demo" / "nets").glob("*.net"))
ARM = ("libQnnHtp.so", "libQnnHtpPrepare.so", "libQnnHtpV73Stub.so")


def net_convs(path):
    """A network file's convolutions, name -> (k, input channels, output channels), and each one's 8-bit weights ("v" lines, in the
    order demo/net.c reads them: [ky][kx][input][output])."""
    ch, convs, weights = {"in8": 4}, {}, {}   # (the input: 960x540x4, demo/net.h's NET_IN_CH)
    for line in path.read_text(encoding="utf-8").splitlines():
        f = line.split()
        if not f or f[0].startswith("#"):
            continue
        if f[0] == "conv":
            convs[f[1]] = (int(f[3]), ch[f[2]], int(f[5]))
            ch[f[1]] = int(f[5])
        elif f[0] in ("add", "prelu"):
            ch[f[1]] = ch[f[2]]
        elif f[0] == "v":
            weights.setdefault(f[1], []).extend(int(x) for x in f[2:])
    return convs, weights


def idle_slot_weights(convs, weights):
    """A guarded network's non-zero weights into or out of channel slots 7, 15, 23 and 31 (the slots whose products the Thor tested gets
    wrong), as (layer, ky, kx, input, output); [] when every such slot is idle."""
    bad = []
    for name, (k, ci, co) in convs.items():
        v = weights[name]
        assert len(v) == k * k * ci * co, name
        for i, x in enumerate(v):
            o, rest = i % co, i // co
            c, kk = rest % ci, rest // ci
            if x and ((ci > 8 and c % 8 == 7) or (co > 8 and o % 8 == 7)):
                bad.append((name, kk // k, kk % k, c, o))
    return bad[:5]


class Packing(unittest.TestCase):
    def test_arm_libraries_are_native_and_the_skel_an_asset(self):
        self.assertIn(r"if ($rel -like 'lib\aarch64-android\*') { $native += $f } else { $binary += $f }", BUILD)
        for lib in ARM:
            self.assertIn("lib\\aarch64-android\\" + lib, BUILD)
        self.assertIn("lib\\hexagon-v73\\unsigned\\libQnnHtpV73Skel.so", BUILD)
        self.assertIn('"lib/arm64-v8a/$($f.Name)"', BUILD)
        self.assertIn("static final String[][] NATIVE", BUILD)

    def test_check_library_is_the_helpers_check_unchanged(self):
        build = re.search(r"\$qnnCheck = .*?throw \"the QNN check library failed", BUILD, re.S).group(0)
        for src in (r"native\qnncheck.c", r"demo\check.c", r"demo\net.c"):
            self.assertIn(src, build)
        self.assertIn("-ffp-contract=off", build)   # (the helper's flag: the reference's float arithmetic as the helper's)
        self.assertIn("'lib/arm64-v8a/libthornpu_qnn.so'", BUILD)

    def test_the_apps_network_table_is_the_files(self):
        # app/java/thornpu/app/Nets.java: every network the app carries, each with its widest layer as its file has it, and guarded only if
        # its file leaves channel slots 7, 15, 23 and 31 idle (the experimental slot-masked layout)
        table = re.findall(r'new Nets\("([a-z0-9-]+)", "[^"]+", (\d+), (\d+), (true|false)\)',
                           (APP / "java" / "thornpu" / "app" / "Nets.java").read_text(encoding="utf-8"))
        self.assertEqual(sorted(t[0] for t in table), NETS)
        for net_id, channels, row, guarded in table:
            convs, weights = net_convs(ROOT / "demo" / "nets" / (net_id + ".net"))
            self.assertEqual(int(channels), max(co for _, _, co in convs.values()), net_id)
            if guarded == "true":
                self.assertGreater(int(channels), 16, net_id)   # (a narrow network needs no guard)
                self.assertEqual(idle_slot_weights(convs, weights), [], net_id)
        rows = [int(t[2]) for t in table]
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(rows[0], 0)

    def test_wrapper_checks_every_network_the_app_carries(self):
        ids = re.search(r"NETS\[\] = \{([^}]*)\}", WRAPPER).group(1)
        self.assertEqual(sorted(re.findall(r'"([a-z0-9-]+)"', ids)), NETS)
        self.assertIn("upscale_check(libdir, path, RUNS, NET_ENC_FILE, answer)", WRAPPER)
        self.assertIn('setenv("ADSP_LIBRARY_PATH", dsp, 1)', WRAPPER)


class HelperPath(unittest.TestCase):
    def test_demo_copies_arm_libraries_only_from_the_named_app_folder(self):
        self.assertNotIn("libQnn*.so", DEMO_SH)   # (no copy of a file the work folder may still hold from 0.5.x)
        self.assertIn('case "$L" in /data/app/*/lib/arm64) ;;', DEMO_SH)
        self.assertIn('case "$L" in *..* | *[!A-Za-z0-9/._=~+-]*)', DEMO_SH)
        self.assertIn('cp "$L/libQnnHtp.so" "$L/libQnnHtpPrepare.so" "$L/libQnnHtpV73Stub.so" libQnnHtpV73Skel.so "$D/"', DEMO_SH)

    def test_app_names_the_folder_as_demo_sh_accepts_it(self):
        work = (JAVA / "Work.java").read_text(encoding="utf-8")
        self.assertIn('p.matches("/data/app/[A-Za-z0-9/._=~+-]+/lib/arm64") || p.contains("..")', work)
        self.assertIn('write(qnnDir, nativeDir() + "\\n")', work)
        self.assertIn('name.startsWith("libQnn") && name.endsWith(".so") && !bundled(name)', work)

    def test_demo_sh_refusals_on_a_shell(self):
        sh = shutil.which("sh")
        if not sh or os.name != "posix":
            self.skipTest("no POSIX shell here")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # demo.sh as app/build.ps1 packs it (the identity check pasted in), on a Thor (getprop faked)
            built = DEMO_SH.replace("@IDENTITY@", (ROOT / "scripts" / "identity.sh").read_text(encoding="utf-8").rstrip("\n"))
            for f in ("demo.sh", "thor-npu-demo", "libthorflow_skel.so", "demo.log"):
                (work / f).write_text(built if f == "demo.sh" else "", encoding="utf-8")
            bin_dir = work / "bin"
            bin_dir.mkdir()
            (bin_dir / "pidof").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            (bin_dir / "getprop").write_text('#!/bin/sh\ncase "$1" in ro.product.manufacturer) echo AYN ;; ro.product.model) echo "AYN Thor" ;; esac\n',
                                             encoding="utf-8")
            for f in ("pidof", "getprop"):
                (bin_dir / f).chmod(0o755)
            env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
            for named, due in (("/data/local/tmp/lib/arm64", "names no app library folder"),
                               ("/data/app/../../data/x/lib/arm64", "names no app library folder"),
                               ("/data/app/x y/lib/arm64", "names no app library folder"),
                               ("/data/app/~~a==/thornpu.app-b==/lib/arm64", "no libQnnHtp.so in the app's libraries")):
                (work / "qnn.dir").write_text(named + "\n", encoding="utf-8")
                r = subprocess.run([sh, str(work / "demo.sh"), "10123"], capture_output=True, text=True, env=env)
                self.assertEqual(r.returncode, 1, (named, r.stdout))
                self.assertIn(due, r.stdout, named)


class Lines(unittest.TestCase):
    """QnnCheck.java reads these lines of check.c's: each must still be printed in this form."""

    def test_check_prints_what_the_reader_reads(self):
        for fmt in ('"network %s: %d operations', "\"Qualcomm's QNN: interface 2.%u, %s, from %s; performance vote in place",
                    '"prepared as the demo runs it in %.0f ms',
                    "\"time: QNN's execute %.2f ms a picture (mean of %d after the first), longest %.2f; copying in %.2f and out %.2f; the whole run %.2f",
                    '"brightness against the 1080p truth: NPU %.2f dB, reference %.2f dB, bilinear %.2f dB (%.2f %% of the answer more than one level from the reference)',
                    '"repeats: %s\\n"', '"SOME ANSWERS DIFFERED"',
                    '"RESULT %s: %s, %.2f ms, %.2f dB (bilinear %.2f), largest layer difference %d',
                    '"RESULT not tested: ', '"RESULT refused: '):
            self.assertIn(fmt, CHECK_C, fmt)
        reader = (JAVA / "QnnCheck.java").read_text(encoding="utf-8")
        for start in ('"QNN-CHECK "', "\"Qualcomm's QNN: \"", '"network "', '"prepared as the demo runs it in "',
                      '"time: "', '"brightness against the 1080p truth: "', '"repeats: "', '"RESULT "'):
            self.assertIn(start, reader, start)
        self.assertIn('printf("QNN-CHECK %d of %d ok\\n", ok, NETS_N)', WRAPPER)


@unittest.skipUnless(shutil.which("cc") and os.name == "posix", "no C compiler here, or not Linux")
class Wrapper(unittest.TestCase):
    """qnncheck.c with -DQNNCHECK_MAIN on the stand-in runtime: the check's lines come back whole, one RESULT a network, the last line said."""

    def test_runs_on_the_stand_in(self):
        try:
            from test_demo import build_fake_runtime   # (unittest discover -s tests)
        except ImportError:
            from tests.test_demo import build_fake_runtime
        with tempfile.TemporaryDirectory() as tmp:
            rt, work, out = (os.path.join(tmp, d) for d in ("rt", "work", "out"))
            build_fake_runtime(rt)
            os.makedirs(work)
            os.makedirs(out)
            for n in NETS:
                shutil.copy(ROOT / "demo" / "nets" / (n + ".net"), work)
            exe = os.path.join(tmp, "qnncheck")
            subprocess.run(["cc", "-O1", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-unused-function", "-DQNNCHECK_MAIN", "-Iselftest",
                            "-Idemo", "app/native/qnncheck.c", "demo/check.c", "demo/net.c", "-lm", "-ldl", "-o", exe], cwd=ROOT, check=True)
            r = subprocess.run([exe, rt, work, out], capture_output=True, text=True, env=dict(os.environ, LD_LIBRARY_PATH=rt), timeout=600)
            lines = r.stdout.splitlines()
            self.assertEqual(lines[0], "skel folder: " + work, r.stdout[:2000])
            self.assertEqual(len([l for l in lines if l.startswith("RESULT ")]), len(NETS), r.stdout[-2000:])
            self.assertRegex(lines[-1], r"^QNN-CHECK \d of %d ok$" % len(NETS))
            self.assertEqual(r.returncode, 0 if lines[-1] == f"QNN-CHECK {len(NETS)} of {len(NETS)} ok" else 1)
            self.assertTrue(all(32 <= ord(ch) < 127 or ch in "\n\t" for ch in r.stdout))
            self.assertTrue(os.path.isfile(os.path.join(out, "qnn-check.txt")))

    def test_text_keeps_every_networks_lines(self):
        # a check of many networks writes far more than the app is handed (TEXT_MAX, 64 KiB), most of it QNN's own messages: those are left
        # out past the limit, with a line saying how many, and every line of the check's own comes back, in order, the QNN-CHECK line last
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "qnncheck")
            subprocess.run(["cc", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", "-Wno-unused-function", "-DQNNCHECK_MAIN",
                            "-Iselftest", "-Idemo", "app/native/qnncheck.c", "demo/check.c", "demo/net.c", "-lm", "-ldl", "-o", exe],
                           cwd=ROOT, check=True)
            lines = ["skel folder: /x"]
            for i in range(12):
                lines.append(f"network net-{i}: 8 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0")
                lines += [f"  qnn[2] QnnDsp <W> message {i}.{j} " + "x" * 100 for j in range(60)]
                lines.append(f"prepared as the demo runs it in {1000 + i} ms")
                lines.append(f"RESULT ok: net-{i}, 1.00 ms, 30.00 dB (bilinear 29.00), largest layer difference 1")
            lines.append("QNN-CHECK 12 of 12 ok")
            raw = ("\n".join(lines) + "\n").encode().replace(b"message 0.1 ", b"message \x01\xff ")
            log = os.path.join(tmp, "qnn-check.txt")
            with open(log, "wb") as f:
                f.write(raw)
            got = subprocess.run([exe, "--text", log], capture_output=True, check=True).stdout
            text = got.decode("ascii")   # (printable alone: the stray bytes became '?')
            out = text.splitlines()
            expect = raw.replace(b"\x01", b"?").replace(b"\xff", b"?").decode("ascii").splitlines()
            qnn = [l for l in expect if l.startswith("  qnn[")]
            self.assertEqual([l for l in out if not l.startswith("  qnn[") and not l.startswith("  (")], [l for l in expect if not l.startswith("  qnn[")])
            kept = [l for l in out if l.startswith("  qnn[")]
            self.assertEqual(kept, qnn[:len(kept)])
            self.assertIn("  qnn[2] QnnDsp <W> message ?? x", text)
            self.assertIn(f"  ({len(qnn) - len(kept)} more of QNN's own lines are left out here: qnn-check.txt has them all)", out)
            self.assertLessEqual(sum(len(l) + 1 for l in kept), 1 << 16)
            self.assertGreater(len(kept), 0)
            self.assertEqual(out[-1], "QNN-CHECK 12 of 12 ok")
            small = os.path.join(tmp, "small.txt")   # (within the limit: the file as it is)
            with open(small, "wb") as f:
                f.write(raw[:4000])
            self.assertEqual(subprocess.run([exe, "--text", small], capture_output=True, check=True).stdout,
                             raw[:4000].replace(b"\x01", b"?").replace(b"\xff", b"?"))


if __name__ == "__main__":
    unittest.main()
