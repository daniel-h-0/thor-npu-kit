#!/usr/bin/env python3
"""Makes the exact check's parameter file and its right answers (selftest/exact.c), for developers of the engine only:

    py -3 -X utf8 selftest/exact/make.py <the engine's private workspace> <folder for the simulator's files>

The weights are random numbers and the pictures are computed, so nothing here comes from Lossless.dll. The right answers are what the engine's own code gives on
Qualcomm's Hexagon simulator, which has matched a real Thor byte for byte. Writes params.bin and sums.h beside this file.
"""
import os
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

W, H, FRAMES = 1920, 1080, 4


def picture(w: int, h: int, level: int, n: int) -> np.ndarray:
    """exact.c's picture(), bit for bit: squares of noise and of smooth slopes, all of them moving."""
    x, y = np.meshgrid(np.arange(w, dtype=np.uint32), np.arange(h, dtype=np.uint32))
    mx = x + np.uint32(3 * n)
    a = (mx * np.uint32(73856093)) ^ (y * np.uint32(19349663)) ^ np.uint32(level * 83492791 & 0xffffffff)
    a ^= a >> np.uint32(13)
    a = a * np.uint32(0x5bd1e995)
    a ^= a >> np.uint32(15)
    s = (mx * np.uint32(level + 1) * np.uint32(2) + y * np.uint32(3)) & np.uint32(511)
    s = np.where(s < 256, s, np.uint32(511) - s)
    return np.where(((mx >> np.uint32(5)) ^ (y >> np.uint32(5))) & np.uint32(1), a & np.uint32(255), s).astype(np.uint8)


def main() -> int:
    root, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    here = Path(__file__).resolve().parent
    work.mkdir(parents=True, exist_ok=True)

    private, mine, seen = str(root / "staging").lower(), str(work).lower(), set()

    def no_owner_files(event, args):   # (the proof that no number below comes from Lossless.dll: of everything kept out of the repository, only this run's own folder is opened)
        if event == "open" and isinstance(args[0], (str, os.PathLike)):
            q = os.path.abspath(os.fspath(args[0])).lower()
            if q.startswith(mine):
                seen.add(os.path.relpath(q, mine))
            elif q.startswith(private) or q.endswith((".dll", ".spv")):
                raise RuntimeError(f"{args[0]} is not to be read here")
    sys.addaudithook(no_owner_files)
    flow, lsfg = root / "tools/thor-npu/flow", root / "tools/thor-npu/lsfg"
    for p in (flow / "kernels", flow, flow / "rpc", lsfg):
        sys.path.insert(0, str(p))
    os.environ["THOR_PRE_GRAPH"] = str(work / "pre_graph.bin")     # (read by alpha_twin on import: never the owner's own)
    import pre_export as pe
    defs = pe.synthetic_defs(7)
    pe.build_graph(pe.build_layers(defs)).write(work / "pre_graph.bin")
    import beta_twin
    beta_twin.beta0_defs = lambda *a, **k: defs["beta0"]
    import delta5_twin as dt
    import gen_export as ge
    import tf_flow_pack as fp
    import twin_conv
    twin_conv._g = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the owner's own weights are not to be read here"))
    g = ge.build_graph(ge.synthetic_defs(3), ["share_grids", "conv_shifts", "fast_mul", "flatcorr_g", "gs_resize_o1", "flatmotion", "gridcopy", "mask_plane"])
    rng = np.random.default_rng(11)
    gain = np.repeat(rng.uniform(0.8, 1.4, (1, 9)), 4, axis=0)
    const = np.repeat(rng.uniform(-4.0, -2.0, (1, 9)), 4, axis=0)
    ip = dt.int_params({"gain": gain, "const": const, "mix_w": rng.normal(0, 0.35, (4, 4, 9)), "mix_b": rng.uniform(-0.5, 1.5, 4),
                        "k_samp": np.full(4, 0.5), "k_feat": np.ones(4)})
    blob, info = fp.build(W, H, frame=True, g=g, d5_ip=ip)
    print(info)
    (here / "params.bin").write_bytes(blob)
    frames = b"TFR1" + struct.pack("<3I", W, H, FRAMES)
    for n in range(FRAMES):
        for level in range(7):
            frames += picture(W >> level, H >> level, level, n).tobytes()
    (work / "frames.bin").write_bytes(frames)

    import frame_sim as fs
    if not (work / "engine.so").exists():
        fs.build(work / "engine.so")
    fs.run(work / "engine.so", here / "params.bin", work / "frames.bin", work, "exact")
    out = fs.read_out(work / "exact.out")
    rows = []
    for key in sorted(out):
        images = out[key]
        for name in fs.NAMES:
            v = images[name]
            print(key, name, v.shape, v.dtype, "distinct values", len(np.unique(v)), "from", v.min(), "to", v.max())
        rows.append("    {" + ", ".join(f"0x{zlib.crc32(images[name].astype('<u2').tobytes()):08x}u" for name in fs.NAMES) + "},   // frame %d" % key[0])
    (here / "sums.h").write_text("// Made by make.py: the right answers of the exact check, as CRC-32 sums of the engine's three outputs for each generated frame\n"
                                 f"enum {{ EXACT_W = {W}, EXACT_H = {H}, EXACT_FRAMES = {FRAMES}, EXACT_SUMS = {len(rows)} }};\n"
                                 "static const uint32_t EXACT[EXACT_SUMS][3] = {\n" + "\n".join(rows) + "\n};\n", encoding="utf-8", newline="\n")
    print((here / "sums.h").read_text(encoding="utf-8"))
    print("opened outside the repository:", ", ".join(sorted(seen)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
