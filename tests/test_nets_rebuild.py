# SPDX-License-Identifier: GPL-3.0-or-later
"""demo/nets' FSRCNNX 16-0-4-1 and ArtCNN C4F16 files rebuilt end to end by tools/nets/rebuild.py from the original shaders in
demo/nets/src and the calibration pictures in demo/nets/calibration, and compared byte for byte with the shipped files; the shaders
and pictures are the ones recorded (upstream release files, our own renders)."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import numpy  # noqa: F401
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


class RebuildTest(unittest.TestCase):
    def test_each_shipped_file_is_rebuilt_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as d:
            for net_id in rebuild.RECIPES:
                with self.subTest(net=net_id):
                    got = rebuild.rebuild(net_id, Path(d)).read_bytes()
                    self.assertEqual(got, (NETS / f"{net_id}.net").read_bytes())


if __name__ == "__main__":
    unittest.main()
