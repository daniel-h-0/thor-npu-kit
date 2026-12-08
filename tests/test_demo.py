# SPDX-License-Identifier: GPL-3.0-or-later
"""The live demos offline: the app's and the helper's protocol numbers agree, the app carries both networks, demo/net.c's reference
(the arithmetic the helper checks the NPU against) parses each network and gives a flat picture back flat, doubled, with the set of numbers
for the picture's height, and (on Linux) its kept networks go through every path on a stand-in for QNN (tests/fake_qnn.c)."""
import ast
import operator
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROTO = (ROOT / "demo" / "proto.h").read_text(encoding="utf-8")
LINK = (ROOT / "app" / "java" / "thornpu" / "app" / "DemoLink.java").read_text(encoding="utf-8")
NETS = sorted(p.stem for p in (ROOT / "demo" / "nets").glob("*.net"))


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def arith(expr: str, names: dict) -> int:
    """An integer expression of numbers, earlier names, + - * and parentheses (no eval)."""
    def value(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return n.value
        if isinstance(n, ast.Name):
            return names[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](value(n.left), value(n.right))
        raise ValueError("not a plain integer expression: " + expr)
    return value(ast.parse(expr.strip(), mode="eval").body)


def c_enum(text: str) -> dict:
    """The values of proto.h's enums (with implicit increments and sums of earlier names)."""
    values = {}
    for body in re.findall(r"enum\s*\{(.*?)\};", text, re.S):
        body = re.sub(r"//[^\n]*", "", body)
        last = -1
        for item in body.split(","):
            item = item.strip()
            if not item:
                continue
            name, _, expr = item.partition("=")
            name = name.strip()
            last = arith(expr, values) if expr.strip() else last + 1
            values[name] = last
    return values


def java_ints(text: str) -> dict:
    """DemoLink's static final ints (in declaration order, so later ones may use earlier ones)."""
    values = {}
    for decl in re.findall(r"static final int ([^;]+);", text):
        for part in decl.split(","):
            name, _, expr = part.partition("=")
            values[name.strip()] = arith(expr, values)
    return values


class Protocol(unittest.TestCase):
    def test_numbers_agree(self):
        c, j = c_enum(PROTO), java_ints(LINK)
        self.assertEqual(int(re.search(r"#define DEMO_MAGIC (0x[0-9a-f]+)u", PROTO).group(1), 16), j["MAGIC"])
        for name in ("HELLO", "NET", "FRAME", "PING", "BYE", "READY", "DONE", "FAIL", "FG", "UP", "W", "H", "MW", "MH", "REGIONS", "REGION",
                     "SET", "INB", "OUTB", "IN", "OUT", "TRUTH", "SIZE"):
            self.assertEqual(c["DEMO_" + name], j[name], name)
        self.assertEqual(j["MSG"], 224)
        self.assertEqual(j["SIZE"], 24892416)

    def test_app_names_the_networks_it_carries(self):
        ids = re.findall(r'new Nets\("([a-z0-9-]+)", "[^"]+"', (ROOT / "app" / "java" / "thornpu" / "app" / "Nets.java").read_text(encoding="utf-8"))
        self.assertEqual(sorted(ids), NETS)
        build = (ROOT / "app" / "build.ps1").read_text(encoding="utf-8")
        self.assertIn(r"demo\nets", build)
        self.assertIn(r"demo\out\thor-npu-demo", build)

    def test_root_scripts_refuse_each_other(self):
        assets = ROOT / "app" / "assets"
        self.assertIn('pidof thor-npu-demo > /dev/null && { echo "busy demo"; exit 1; }', (assets / "go.sh").read_text(encoding="utf-8"))
        demo = (assets / "demo.sh").read_text(encoding="utf-8")
        self.assertIn('[ -d "/dev/thor-npu-$d" ] && { echo "busy $d"; exit 1; }', demo)
        self.assertIn('echo "started demo"', demo)
        for f in assets.glob("*.sh"):
            self.assertNotIn(b"\r", f.read_bytes(), f.name)


def reach(net_file):
    """How far an output pixel sees, at most: the radii of a network's convolutions summed (no path through it is longer)."""
    return sum((int(l.split()[3]) - 1) // 2 for l in Path(net_file).read_text(encoding="utf-8").splitlines() if l.startswith("conv "))


@unittest.skipUnless(shutil.which("cc") and os.name == "posix", "no C compiler here, or not Linux")   # (net.c needs dlfcn.h)
class Reference(unittest.TestCase):
    H, W = 40, 40

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = os.path.join(cls.tmp.name, "net_ref")
        subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-Iselftest", "-Idemo", "demo/net.c", "tests/net_ref_main.c", "-lm", "-ldl",
                        "-o", cls.exe], cwd=ROOT, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ref(self, net_file, h, w, *mode, check=True):
        src, out = os.path.join(self.tmp.name, "in8"), os.path.join(self.tmp.name, "answer")
        with open(src, "wb") as f:
            f.write(bytes([128, 0, 0, 0]) * (h * w))
        r = subprocess.run([self.exe, str(net_file), str(h), str(w), src, out] + list(mode), capture_output=True, text=True, check=check)
        return r, (Path(out).read_bytes() if r.returncode == 0 else b"")

    def test_flat_picture_comes_back_flat(self):
        # 40 rows (or more) take the 540p set (q540), 608 the 720p set (q720), as net.c chooses (600 rows or fewer: q540). "Away from the
        # edges" is past the network's reach: its convolutions' radii summed, at least 10 (QuickSRNet Large sees 13 pixels, SESR M11 15).
        for net in NETS:
            m = max(10, reach(ROOT / "demo" / "nets" / (net + ".net")))
            for h, w, due in ((max(self.H, 2 * m + 20), max(self.W, 2 * m + 20), "q540"), (608, max(24, 2 * m + 4), "q720")):
                for mode in ([], ["plain"]):
                    r, a = self.ref(ROOT / "demo" / "nets" / (net + ".net"), h, w, *mode)
                    name, ops, chosen = r.stdout.split()
                    self.assertEqual((name, chosen), (net, due))
                    self.assertGreater(int(ops), 0)
                    self.assertEqual(len(a), h * w * 4)
                    # away from the edges every pixel computes the same: each of the four sub-pixels exactly flat, the four within a
                    # few levels of each other (the network's own small phase differences, larger with ordinary rounding; QuickSRNet S
                    # and M give 3, the same in both modes, having no PReLU) near the input's
                    phases = [{a[4 * (y * w + x) + c] for y in range(m, h - m) for x in range(m, w - m)} for c in range(4)]
                    self.assertTrue(all(len(p) == 1 for p in phases), (net, h, mode, phases))
                    levels = [p.pop() for p in phases]
                    self.assertLessEqual(max(levels) - min(levels), 3 if not mode else 4, (net, h, mode, levels))
                    self.assertLessEqual(abs(sum(levels) / 4 - 128), 6, (net, h, mode, levels))

    def test_sets_switch_at_601_rows(self):
        net = ROOT / "demo" / "nets" / (NETS[0] + ".net")
        for h, due in ((600, "q540"), (601, "q720")):
            self.assertEqual(self.ref(net, h, 2)[0].stdout.split()[2], due)

    def test_shipped_networks_parse_as_before(self):
        # what the parser made of each file before it refused malformed lines (2026-12-07, Kit df77061): id, operations, answer, the sets,
        # and each set's numbers under both encodings as net_kept_hash hashes them. A comment line changed since; no number did. The zoo
        # networks' lines are their first parse here (2026-12-07, when they were added).
        before = {"artcnn-c4f16": "artcnn-c4f16 8 c6 q540:0 q720:601 12ed0cb4a4bff4e0 9de504897386be49 25f01fb5a844bdea 5b9e133281dd05c3",
                  "fsrcnnx-16-0-4-1": "fsrcnnx-16-0-4-1 13 c9 q540:0 q720:601 beb60d57c8edbd11 9fc251ece8f7560c 52e9ce98ba20d1ec 105d737ed6d70d19",
                  "quicksrnet-large": "quicksrnet-large 15 a15 q540:0 q720:601 8a77b7331b790384 677f05045243fb05 adb3e48716d2c173 d176d32a4177d642",
                  "quicksrnet-medium-guard": "quicksrnet-medium-guard 7 c7 q540:0 q720:601 7db8a51561e24f68 ae879fe69abc990b 83a13c34c268d8fe 554278a6d9205d89",
                  "quicksrnet-medium": "quicksrnet-medium 7 c7 q540:0 q720:601 810441311fc6438c c44dff21ca9f712f a28789a962f3c9ca e3e451fc2ed2f9c5",
                  "quicksrnet-small-guard": "quicksrnet-small-guard 4 c4 q540:0 q720:601 68e4437f65f96cc7 7cec4d10bce4c5f0 f7090fbd5bd57c7d e796e760660fe0c6",
                  "quicksrnet-small": "quicksrnet-small 4 c4 q540:0 q720:601 425685db792ae85b 730a3279a0fa78cc ed2578a25b2d6099 0a00e6ff292fa502",
                  "sesr-m11": "sesr-m11 16 a16 q540:0 q720:601 89e1acefafa9a325 716572f46aff8874 d663075c754bddf7 51bcdffdc3349f32",
                  "sesr-m5": "sesr-m5 10 a10 q540:0 q720:601 3a8a7013764d1a10 cd105bd155da0257 95ab0c27026ed1ad bc7674c4ecf276b6",
                  "sesr-m7": "sesr-m7 12 a12 q540:0 q720:601 c235a97a08f994c7 9232682cfc8890f0 62122f05494ea519 5229dda28b7f7512"}
        self.assertEqual(sorted(before), NETS)
        for net, due in before.items():
            r = subprocess.run([self.exe, str(ROOT / "demo" / "nets" / (net + ".net")), "parsed"], capture_output=True, text=True, check=True)
            self.assertEqual(r.stdout.strip(), due, net)

    def test_malformed_lines_are_refused(self):
        # every word of a line read whole, and nothing after its last: a line that is not refuses the file (it was read in part before)
        lines = (ROOT / "demo" / "nets" / "fsrcnnx-16-0-4-1.net").read_text(encoding="utf-8").splitlines()

        def first(prefix):
            return next(i for i, l in enumerate(lines) if l.startswith(prefix))
        conv, act, alpha, w, v, b = (first(p) for p in ("conv ", "act ", "alpha ", "w ", "v ", "b "))
        changes = {
            "an id with a second name": (first("id "), lambda l: l + " other"),
            "an out with a second name": (first("out "), lambda l: l + " other"),
            "a conv with a word too many": (conv, lambda l: l + " 7"),
            "a conv's kernel not a whole number": (conv, lambda l: l.replace(" 1 ", "x 1 ", 1)),
            "a conv's channels not a whole number": (conv, lambda l: l + "x"),
            "a prelu with a word too many": (first("prelu "), lambda l: l + " in8"),
            "an add with a word too many": (first("add "), lambda l: l + " in8") if any(l.startswith("add ") for l in lines) else None,
            "an act with a value too many": (act, lambda l: l + " 0"),
            "an act's scale not a number": (act, lambda l: l.replace(l.split()[2], l.split()[2] + "z", 1)),
            "an act's offset not a whole number": (act, lambda l: l + ".5"),
            "an alpha with a byte too many": (alpha, lambda l: l + " 1"),
            "an alpha byte not a whole number": (alpha, lambda l: l + "x"),
            "a w scale not a number": (w, lambda l: l + "z"),
            "a v weight not a whole number": (v, lambda l: l + ".0"),
            "a b value not a whole number": (b, lambda l: l + "e1"),
            "a b value beyond 32 bits": (b, lambda l: l.rsplit(" ", 1)[0] + " 4294967296"),
        }
        for what, change in changes.items():
            if change is None:
                continue
            i, f = change
            text = lines[:i] + [f(lines[i])] + lines[i + 1:]
            bad = os.path.join(self.tmp.name, "bad.net")
            Path(bad).write_text("\n".join(text) + "\n", encoding="utf-8")
            with self.subTest(what):
                r, _ = self.ref(bad, 8, 8, check=False)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("line %d:" % (i + 1), r.stderr)

    def test_incomplete_or_misplaced_sets_are_refused(self):
        lines = (ROOT / "demo" / "nets" / (NETS[0] + ".net")).read_text(encoding="utf-8").splitlines()
        second = lines.index("ranges q720 601")
        cases = {
            "an act missing in the second set": ([l for i, l in enumerate(lines) if not (i > second and l.startswith("act c1 "))],
                                                 "not all its numbers in the set q720"),
            "a weight in the second set": (lines + [next(l for l in lines if l.startswith("w "))], "act and b lines only"),
            "rows not increasing": (lines[:second] + ["ranges q720 0"] + lines[second + 1:], "not more than the set before"),
            "an act twice in a set": (lines + [next(l for l in lines[second:] if l.startswith("act "))], "twice in a set"),
        }
        for what, (text, due) in cases.items():
            bad = os.path.join(self.tmp.name, "bad.net")
            Path(bad).write_text("\n".join(text) + "\n", encoding="utf-8")
            r, _ = self.ref(bad, 8, 8, check=False)
            self.assertNotEqual(r.returncode, 0, what)
            self.assertIn(due, r.stderr, what)


def build_fake_runtime(folder: str, system: bool = True) -> None:
    """tests/fake_qnn.c as libQnnHtp.so, libcdsprpc.so and (system) libQnnSystem.so in folder."""
    os.makedirs(folder, exist_ok=True)
    parts = [("HTP", "libQnnHtp.so"), ("RPC", "libcdsprpc.so")] + ([("SYSTEM", "libQnnSystem.so")] if system else [])
    for part, lib in parts:
        subprocess.run(["cc", "-O1", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-Iselftest", "-Idemo", "-DFAKE_" + part,
                        "tests/fake_qnn.c", "-ldl", "-o", os.path.join(folder, lib)], cwd=ROOT, check=True)


@unittest.skipUnless(shutil.which("cc") and os.name == "posix", "no C compiler here, or not Linux")
class Kept(unittest.TestCase):
    """demo/net.c's kept networks (net_graph_load) through every path, on tests/fake_qnn.c, under the address and behaviour sanitizers."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = os.path.join(cls.tmp.name, "net_kept")
        subprocess.run(["cc", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-Iselftest", "-Idemo", "demo/net.c", "tests/net_kept_main.c", "-lm", "-ldl", "-o", cls.exe], cwd=ROOT, check=True)
        cls.rt, cls.rt_nosys = os.path.join(cls.tmp.name, "rt"), os.path.join(cls.tmp.name, "rt_nosys")
        build_fake_runtime(cls.rt)
        build_fake_runtime(cls.rt_nosys, system=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=self.tmp.name)
        self.net = str(ROOT / "demo" / "nets" / (NETS[0] + ".net"))

    def load(self, h=540, w=960, folder=None, encoding=0, rt=None, net=None, **env):
        rt = rt or self.rt
        e = dict(os.environ, LD_LIBRARY_PATH=rt, **env)
        r = subprocess.run([self.exe, "load", rt, net or self.net, str(h), str(w), folder or self.folder, str(encoding)],
                           capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        first, note = r.stdout.splitlines()[:2]
        f = first.split()
        self.assertEqual(f[-1], "ready", first)   # the answer the graph was made for
        return " ".join(f[1:f.index("saved")]), int(f[f.index("saved") + 1]), f[f.index("set") + 1], f[f.index("answer") + 1], note

    def kept_file(self, h=540, w=960):
        return Path(self.folder) / f"{NETS[0]}_{w}x{h}.qnnctx"

    def test_file_cases(self):
        r = subprocess.run([self.exe, "files", self.folder], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "ok")

    def test_missing_then_loaded(self):
        word, saved, chosen, answer, note = self.load()
        self.assertEqual((word, saved, chosen), ("missing", 1, "q540"), note)
        self.assertEqual(self.kept_file().stat().st_mode & 0o777, 0o600)
        again = self.load()
        self.assertEqual(again[:3], ("loaded", 0, "q540"), again[4])
        self.assertEqual(again[3], answer)

    def test_truncated_or_damaged_is_prepared_and_kept_anew(self):
        self.load()
        path = self.kept_file()
        for spoil in ("truncate", "damage"):
            data = bytearray(path.read_bytes())
            if spoil == "truncate":
                data = data[:-1]
            else:
                data[150] ^= 0xFF
            path.write_bytes(bytes(data))
            word, saved, _, _, note = self.load()
            self.assertEqual((word, saved), ("unreadable", 1), note)
            self.assertEqual(self.load()[0], "loaded")

    def test_another_qnn_build(self):
        self.load()
        word, saved, _, _, note = self.load(FAKE_QNN_BUILD="fake 2.53")
        self.assertEqual((word, saved), ("other QAIRT", 1), note)
        self.assertIn("fake 2.52", note)
        self.assertEqual(self.load(FAKE_QNN_BUILD="fake 2.53")[0], "loaded")
        self.assertEqual(self.load()[0], "other QAIRT")

    def test_another_network_or_encoding(self):
        self.load()
        word, saved, _, _, note = self.load(encoding=1)
        self.assertEqual((word, saved), ("other network", 1), note)
        # the other network's numbers under the same id and size: FSRCNNX's file renamed to ArtCNN's id
        other = Path(self.folder) / "other.net"
        other.write_text((ROOT / "demo" / "nets" / (NETS[1] + ".net")).read_text(encoding="utf-8").replace("id " + NETS[1], "id " + NETS[0]),
                         encoding="utf-8")
        self.assertEqual(self.load(net=str(other))[0], "other network")

    def test_refused_by_qnn_or_unknown_description(self):
        self.load()
        word, saved, _, _, note = self.load(FAKE_QNN_REFUSE="1")
        self.assertEqual((word, saved), ("refused", 1), note)
        self.assertIn("QNN refused it", note)
        self.assertEqual(self.load(FAKE_QNN_INFO="9")[0], "refused")
        for version in ("1", "2", "3"):
            self.assertEqual(self.load(FAKE_QNN_INFO=version)[0], "loaded", version)
        # the reference upscaler's checks only: the tensors' names and byte counts; another description of the same bytes is only remarked on
        # (and the memory is registered as QNN lists each tensor: the fake runs nothing else)
        word, _, _, _, note = self.load(FAKE_QNN_DESCRIBE="plain")
        self.assertEqual(word, "loaded", note)
        self.assertIn("in8 is described otherwise", note)
        word, _, _, _, note = self.load(FAKE_QNN_DESCRIBE="flat")
        self.assertEqual(word, "loaded", note)
        self.assertIn("QNN lists its in8 otherwise than 1x540x960x4 (3 dimensions; used as listed)", note)
        for describe, due in (("rename", "names a tensor other"), ("small", "is not 540x960x4 bytes")):
            word, saved, _, _, note = self.load(FAKE_QNN_DESCRIBE=describe)
            self.assertEqual((word, saved), ("refused", 1), note)
            self.assertIn(due, note)

    def test_720p_takes_its_own_set(self):
        for h, w, due in ((720, 1280, "q720"), (600, 64, "q540"), (601, 64, "q720")):
            word, saved, chosen, answer, note = self.load(h, w)
            self.assertEqual((word, saved, chosen), ("missing", 1, due), note)
            self.assertEqual(self.load(h, w)[:4], ("loaded", 0, due, answer))

    def test_without_system_library_or_folder(self):
        word, saved, _, _, note = self.load(rt=self.rt_nosys)
        self.assertEqual((word, saved), ("no System library", 0), note)
        self.assertFalse(self.kept_file().exists())
        r = subprocess.run([self.exe, "load", self.rt, self.net, "540", "960", "-"], capture_output=True, text=True,
                           env=dict(os.environ, LD_LIBRARY_PATH=self.rt))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("kept off saved 0"), r.stdout)

    def test_parts_a_dead_process_left_go(self):
        # a part a process left as it died goes at the next keep once a minute old, an older build's name too; a younger one, perhaps
        # another process's at work, stays
        names = (f"{NETS[0]}_64x100.qnnctx.4242.part", f"{NETS[0]}_64x110.qnnctx.part", f"{NETS[0]}_64x120.qnnctx.4343.part")
        old, older_build, young = (Path(self.folder) / n for n in names)
        for p in (old, older_build, young):
            p.write_bytes(b"part")
        t = time.time() - 120
        for p in (old, older_build):
            os.utime(p, (t, t))
        word, saved, _, _, note = self.load()
        self.assertEqual((word, saved), ("missing", 1), note)
        self.assertEqual(sorted(p.name for p in Path(self.folder).glob("*.part")), [young.name])

    def test_at_most_eight_kept(self):
        for h in range(100, 200, 10):
            self.load(h, 64)
        kept = sorted(p.name for p in Path(self.folder).glob("*.qnnctx"))
        self.assertEqual(len(kept), 8)
        self.assertEqual(kept[0], f"{NETS[0]}_64x120.qnnctx")   # the two used longest ago went
        self.assertFalse(list(Path(self.folder).glob("*.part")))


if __name__ == "__main__":
    unittest.main()
