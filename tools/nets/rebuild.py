# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuilds demo/nets' FSRCNNX 16-0-4-1 and ArtCNN C4F16 files from their original weights (demo/nets/src) and the calibration pictures
(demo/nets/calibration), the way the shipped files were made, and compares each with the shipped file byte for byte.
  rebuild.py [--out <folder>]      the rebuilt files go to --out (default: a temporary folder); exit 1 if any differs
The recipes, as found (the shipped files were made with them on 2026-12-05):
- fsrcnnx-16-0-4-1: cnn_export.py export of the shader, then cnn_npu.py write's 8-bit network at --pct 99.9 (not its default 99.99):
  the q540 set calibrated on the 540p pictures drawn with one sample a pixel, the q720 set on the 720p pictures drawn with four.
- artcnn-c4f16: artcnn_npu.py write's 8-bit network at its default --pct 99.99, the q540 set on the 540p pictures drawn with four
  samples a pixel, the q720 set on the same 720p pictures. artcnn_npu.py, not cnn_npu.py: cnn_npu.py computes the same numbers, but
  names the tensors c1..c8 and a7 where the shipped file, as artcnn_npu.py writes it, has c0..c6 and s.
Then net_pack.py packs both sets, under the header lines below. Both write steps calibrate on frames 0_19, 1_29, 2_19 and 3_29 (their
default --calib) and read only each picture's brightness rounded to 8 bits, which is what demo/nets/calibration holds. This runs those
steps' own functions on those pictures, as write runs them on a dump's pictures.
Run with python -I -X utf8 (the shaders are only parsed).
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import artcnn_int8 as sim  # noqa: E402
import artcnn_npu  # noqa: E402
import cnn_export as cx  # noqa: E402
import cnn_npu  # noqa: E402
import net_pack  # noqa: E402

NETS = HERE.parents[1] / "demo" / "nets"
FRAMES = ("0_19", "1_29", "2_19", "3_29")
RECIPES = {
    "fsrcnnx-16-0-4-1": {
        "shader": "FSRCNNX_x2_16-0-4-1.glsl", "tool": "cnn_npu", "pct": 99.9, "q540": "540p-1spp", "q720": "720p-4spp",
        "header": [
            "FSRCNNX x2 16-0-4-1, a 2x network on the brightness. Copyright (C) 2017-2021 igv. LGPL-3.0-or-later: LICENSES/LGPL-3.0.txt"
            " (with LICENSES/GPL-3.0.txt).",
            "Its weights and PReLU slopes in 8 bits for the NPU (quantized 2026-12-05), with two sets of activation ranges calibrated on"
            " 540p and on 720p pictures:",
            "q540 for pictures of up to 600 rows, q720 for larger ones. Its last layer gives the four pixels of each 2x2 block; the shader"
            " version's",
            "sub-pixel step is done by whoever shows it."]},
    "artcnn-c4f16": {
        "shader": "ArtCNN_C4F16.glsl", "tool": "artcnn_npu", "pct": 99.99, "q540": "540p-4spp", "q720": "720p-4spp",
        "header": [
            "ArtCNN C4F16, a 2x network on the brightness. Copyright (c) 2024 Joao Chrisostomo, Kacper Michajlow. MIT License:"
            " LICENSES/ArtCNN-MIT.txt.",
            "Its weights in 8 bits for the NPU (quantized 2026-12-05), with two sets of activation ranges calibrated on 540p and on 720p"
            " pictures:",
            "q540 for pictures of up to 600 rows, q720 for larger ones. A ReLU is an activation encoded with offset 0."]},
}


def pictures(folder):
    """One set's calibration pictures as write calibrates on them: the 8-bit brightness over 255, float32, in --calib order."""
    out = []
    for f in FRAMES:
        p = NETS / "calibration" / folder / f"{f}.png"
        with Image.open(p) as im:
            if im.mode != "L":
                raise SystemExit(f"{p}: not an 8-bit grey picture ({im.mode})")
            out.append(np.asarray(im).astype(np.float32) / 255)
    return out


def quant_cnn_npu(shader, work, pct, sets):
    """cnn_npu.py write's steps (no --grid, --guard, --mask or --keep-sums): the plan, and each set's quant.txt."""
    cnn = work / (shader.stem + ".cnn")
    cx.export(shader, cnn)
    nodes, final = cnn_npu.network(cnn)
    texts = []
    for folder in sets:
        quant = cnn_npu.calibrate(nodes, final, pictures(folder), pct)
        texts.append(cnn_npu.Q8.from_float(nodes, final, quant).text(cnn.stem, nodes, final))
    return "\n".join(cnn_npu.plan_lines(nodes) + [f"out {final}"]) + "\n", texts


def quant_artcnn_npu(shader, pct, sets):
    """artcnn_npu.py write's steps: its calibrate on the pictures (the input fixed at 0..1), its plan and quant.txt."""
    layers = sim.parse(shader.read_text(encoding="utf-8"))
    texts = []
    for folder in sets:
        q = sim.Quant(8, pct)
        for y in pictures(folder):
            sim.forward(layers, np.round(y * 255) / 255, observe=q.observe)
        q.lo["in"], q.hi["in"] = 0.0, 1.0
        texts.append(artcnn_npu.quant_text(layers, q))
    return "\n".join(artcnn_npu.PLAN + ["out c6"]) + "\n", texts


def rebuild(net_id, out):
    r = RECIPES[net_id]
    shader = NETS / "src" / r["shader"]
    work = out / f"{net_id}.work"
    work.mkdir(parents=True, exist_ok=True)
    sets = (r["q540"], r["q720"])
    if r["tool"] == "cnn_npu":
        plan, texts = quant_cnn_npu(shader, work, r["pct"], sets)
    else:
        plan, texts = quant_artcnn_npu(shader, r["pct"], sets)
    (work / "plan.txt").write_text(plan, encoding="ascii", newline="\n")
    for name, text in zip(("quant_540.txt", "quant_720.txt"), texts):
        (work / name).write_text(text, encoding="ascii", newline="\n")
    text = net_pack.pack(net_id, work / "plan.txt", work / "quant_540.txt", work / "quant_720.txt", r["header"])
    path = out / f"{net_id}.net"
    path.write_bytes(text.encode("utf-8"))
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        out = a.out or Path(tmp)
        bad = 0
        for net_id in RECIPES:
            path = rebuild(net_id, out)
            same = path.read_bytes() == (NETS / f"{net_id}.net").read_bytes()
            bad += not same
            print(f"{net_id}.net: {path.stat().st_size} bytes, {'byte for byte the shipped file' if same else 'DIFFERS from the shipped file'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
