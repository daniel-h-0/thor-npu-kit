# SPDX-License-Identifier: GPL-3.0-or-later
"""demo/nets' FSRCNNX 16-0-4-1 and ArtCNN C4F16 files rebuilt end to end by tools/nets/rebuild.py from the original shaders in
demo/nets/src and the calibration pictures in demo/nets/calibration, and compared with the shipped files (byte for byte, or field by
field on another numpy or BLAS: see RebuildTest); the shaders and pictures are the ones recorded (upstream release files, our own
renders)."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import numpy
    import PIL  # noqa: F401
except ImportError:
    if os.environ.get("KIT_REQUIRE_NUMPY"):
        raise
    raise unittest.SkipTest("tools/nets needs numpy and Pillow")
sys.path.insert(0, str(ROOT / "tools" / "nets"))
import rebuild  # noqa: E402

NETS = ROOT / "demo" / "nets"
SHADERS = {   # the upstream release files, byte for byte
    "FSRCNNX_x2_16-0-4-1.glsl": "d5a24a271e5d9a3f7f7a053b150c460a44c25b3cf7f770857d57cc3a2e1c9965",
    "ArtCNN_C4F16.glsl": "03d0b3d31cb82c898a94a46663021a3e8f02c5a21d69c5cfdf0208de4bfd453e",
}


def sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def recorded_pictures():
    """demo/nets/calibration/README.md's table: (set, frame, sha256) for each picture."""
    rows = []
    for line in (NETS / "calibration" / "README.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip(" `") for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and len(cells[2]) == 64 and cells[1].endswith(".png"):
            rows.append(tuple(cells))
    return rows


class SourcesTest(unittest.TestCase):
    def test_the_shaders_are_the_release_files(self):
        self.assertEqual(sorted(p.name for p in (NETS / "src").iterdir()), sorted(SHADERS))
        for name, want in SHADERS.items():
            self.assertEqual(sha256(NETS / "src" / name), want, name)

    def test_the_pictures_are_the_recorded_ones(self):
        rows = recorded_pictures()
        sets = {r["q540"] for r in rebuild.RECIPES.values()} | {r["q720"] for r in rebuild.RECIPES.values()}
        want = {(s, f"{f}.png") for s in sets for f in rebuild.FRAMES}
        self.assertEqual({(s, f) for s, f, _ in rows}, want)
        have = {(p.parent.name, p.name) for p in (NETS / "calibration").glob("*/*") if p.is_file()}
        self.assertEqual(have, want)
        for s, f, h in rows:
            self.assertEqual(sha256(NETS / "calibration" / s / f), h, f"{s}/{f}")


SCALE_RTOL = 1e-6   # far below one 8-bit level; float32 sums in another order move a scale by about 1e-8 of itself


def fields(got, want):
    """got against want, field by field: (differing words or integers, float fields that differ, their largest relative difference)."""
    bad, floats, worst = [], 0, 0.0
    g, w = got.decode("utf-8").splitlines(), want.decode("utf-8").splitlines()
    if len(g) != len(w):
        return [f"{len(g)} lines, not {len(w)}"], 0, 0.0
    for n, (a, b) in enumerate(zip(g, w), 1):
        ta, tb = a.split(), b.split()
        if a.startswith("#") or len(ta) != len(tb):
            if a != b:
                bad.append(f"line {n}")
            continue
        for x, y in zip(ta, tb):
            if x == y:
                continue
            try:
                int(x), int(y)
                bad.append(f"line {n}: {x} for {y}")
                continue
            except ValueError:
                pass
            try:
                fx, fy = float(x), float(y)
            except ValueError:
                bad.append(f"line {n}: {x} for {y}")
                continue
            floats += 1
            worst = max(worst, abs(fx - fy) / max(abs(fy), 1e-300))
    return bad, floats, worst


class RebuildTest(unittest.TestCase):
    def test_each_shipped_file_is_rebuilt(self):
        """Byte for byte with the numpy builds that made the files (numpy 2.5 wheels, on Windows and on Linux). With another numpy or
        BLAS the float32 sums of the calibration run in another order: every word and integer must still be the same, and each scale
        within SCALE_RTOL of the shipped one."""
        with tempfile.TemporaryDirectory() as d:
            for net_id in rebuild.RECIPES:
                with self.subTest(net=net_id):
                    got = rebuild.rebuild(net_id, Path(d)).read_bytes()
                    want = (NETS / f"{net_id}.net").read_bytes()
                    if got == want:
                        print(f"\n{net_id}.net: byte for byte", file=sys.stderr)
                        continue
                    bad, floats, worst = fields(got, want)
                    print(f"\n{net_id}.net: not byte for byte with numpy {numpy.__version__}: every word and integer "
                          f"{'the same' if not bad else 'NOT the same: ' + '; '.join(bad[:5])}, {floats} scales differ, "
                          f"by at most {worst:.2e} of themselves", file=sys.stderr)
                    self.assertEqual(bad, [])
                    self.assertLessEqual(worst, SCALE_RTOL)


if __name__ == "__main__":
    unittest.main()
