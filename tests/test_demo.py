"""The live demos offline: the app's and the helper's protocol numbers agree, the app carries both networks, and demo/net.c's reference
(the arithmetic the helper checks the NPU against) parses each network and gives a flat picture back flat, doubled."""
import ast
import operator
import os
import re
import shutil
import subprocess
import tempfile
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
        ids = re.findall(r'\{"([a-z0-9-]+)", "[^"]+"\}', (ROOT / "app" / "java" / "thornpu" / "app" / "UpRenderer.java").read_text(encoding="utf-8"))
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


@unittest.skipUnless(shutil.which("cc"), "no C compiler here")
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

    def test_flat_picture_comes_back_flat(self):
        src = os.path.join(self.tmp.name, "in8")
        with open(src, "wb") as f:
            f.write(bytes([128, 0, 0, 0]) * (self.H * self.W))
        for net in NETS:
            for mode in ([], ["plain"]):
                out = os.path.join(self.tmp.name, "answer")
                r = subprocess.run([self.exe, str(ROOT / "demo" / "nets" / (net + ".net")), str(self.H), str(self.W), src, out] + mode,
                                   capture_output=True, text=True, check=True)
                name, ops = r.stdout.split()
                self.assertEqual(name, net)
                self.assertGreater(int(ops), 0)
                a = Path(out).read_bytes()
                self.assertEqual(len(a), self.H * self.W * 4)
                inner = [a[4 * (y * self.W + x) + c] for y in range(10, self.H - 10) for x in range(10, self.W - 10) for c in range(4)]
                # flat (within rounding) and near the input's level (a network's own small offset allowed)
                self.assertLessEqual(max(inner) - min(inner), 2, (net, mode, min(inner), max(inner)))
                self.assertLessEqual(abs(sum(inner) / len(inner) - 128), 6, (net, mode, min(inner), max(inner)))


if __name__ == "__main__":
    unittest.main()
