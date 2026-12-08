# SPDX-License-Identifier: GPL-3.0-or-later
"""ArtCNN C4F16 with its own weights on the Thor's NPU (an NPU model runner's plan mode with its own 8-bit numbers: the lab's, not part of this kit), judged against
artcnn_int8.py's simulation of the same 8 bits.
  artcnn_npu.py write <ArtCNN_C4F16.glsl> <dump folder> <out folder> [--pct 99.99] [--calib 0:19,1:29,2:19,3:29] [--scenes 0123]
                [--frames 19:39] [--layers 3:30] [--pictures <folder> --chroma <spline36 results>]
  artcnn_npu.py judge <out folder> <qnn-net-run output folder> [--only <s>_<t>] [--gate] [--pictures <folder> --chroma <...>]
  artcnn_npu.py layers <out folder> <qnn-net-run output folder of device/plan_all.txt on device/input_one.txt>
  artcnn_npu.py check <out folder> <the same folder as layers>
write makes, for one picture size (the dump's), out/device/ to push: quant.txt (the network's numbers as the plan mode reads them,
ranges calibrated exactly as artcnn_int8.py --int8 calibrates them), plan.txt (the network's plan), plan_all.txt (every
tensor read back), in/<s>_<t>.raw (the NPU's input: 8-bit brightness and three zero channels), input_list.txt (every frame, then
the first again, to see that a rerun gives the same bytes) and input_one.txt (the --layers frame); and, staying on the PC,
out/frames.txt, out/want/<s>_<t>.raw (numpy's 8-bit answer, H x W x 4) and out/want_layers/<tensor>.raw (numpy's integers for
each tensor of the --layers frame). --pictures: the 1080p pictures from numpy's answers; with artcnn_int8.py's --chroma they must
equal its --int8 pictures byte for byte.
judge: per output channel, how far the NPU's answer is from numpy's (largest, signed mean, share off by more than 1 and 2 levels),
whether a one-pixel shift fits better (a layout fault would), and whether the repeated frame came back the same; --pictures makes
the 1080p pictures from the NPU's answers, to score against the truth. Pass, set before the first run: every channel's signed mean within 0.25 of a
level and under 0.5 % of values more than 2 levels off (numpy and the HTP round differently, so exact bytes are not expected).
That byte bar proved too tight: on 2026-12-05 it failed (2.0 % more than 2 levels off from 540p, 0.9 % from 720p, so judge exits
2) while the pictures scored the same as the simulation within 0.01 dB and check found nothing but rounding; read the scores too.
--gate only asks whether the answer is plausible at all (under 5 % more than 8 levels off), for a round to decide whether to go on.
layers: the same comparison for each tensor of one frame against numpy's own chain (one level per layer compounds down the chain).
check: each layer run alone in numpy on the NPU's own input tensor of that frame, against the NPU's output; exit 2 if any value is
more than one level off (rounding alone stays within one; a lane or layout fault would not).
Run with py -3 -I -X utf8 (the shader is downloaded data, only parsed here).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artcnn_int8 as sim  # noqa: E402

NAMES = {"in": "in8", "sum": "s"}                    # the simulation's tensor names -> the plan's
INPUT = ["in8", "c0", "c1", "c2", "c3", "c4", "s"]   # what each convolution c0..c6 reads
PLAN = ["conv c0 in8 3 1 16"] + [f"conv c{i} c{i - 1} 3 1 16" for i in range(1, 6)] + ["add s c5 c0", "conv c6 s 3 1 4"]
TENSORS = ["c0", "c1", "c2", "c3", "c4", "c5", "s", "c6"]


def calibrate(layers, dump, calib, pct):
    """artcnn_int8.py's ranges, the same way: the --calib frames, each range from the percentile, the input fixed at 0..1."""
    q = sim.Quant(8, pct)
    for item in calib.split(","):
        sc, t = item.split(":")
        y, _, _ = sim.ycbcr(sim.load(dump / f"{sc}_{int(t):02d}_in.ppm"))
        sim.forward(layers, np.round(y * 255) / 255, observe=q.observe)
    q.lo["in"], q.hi["in"] = 0.0, 1.0
    return q


def grid(q, n):
    """Quant's step and zero point for tensor n."""
    s = (q.hi[n] - q.lo[n]) / 255
    return s, float(np.round(-q.lo[n] / s))


def quant_text(layers, q):
    enc = {NAMES.get(n, n): grid(q, n) for n in q.lo}
    lines = ["# ArtCNN C4F16 (Artoriuz, MIT) in 8 bits for an NPU model runner's plan mode, from artcnn_npu.py write"]
    for n, (s, z) in enc.items():
        lines.append(f"act {n} {s!r} {-int(z)}")
    lines.append(f"act c6 {1 / 255!r} 0")             # the output is the brightness itself, 0..1 in 255 steps (artcnn_int8.py)
    for i, (w, b, relu) in enumerate(layers):
        name = f"c{i}"
        if relu:                                      # the ReLU is the encoding's floor: it holds only if that range starts at 0
            assert enc[name][1] == 0, (name, q.lo[name])
        if w.shape[2] == 1:                           # the input as four channels, the last three zero (and their weights)
            w = np.concatenate([w, np.zeros(w.shape[:2] + (3, w.shape[3]), np.float32)], axis=2)
        s = np.abs(w).reshape(-1, w.shape[-1]).max(axis=0) / 127          # as artcnn_int8.wq, in float32
        v = np.clip(np.round(w / s), -127, 127).astype(np.int32)
        in_scale = 1 / 255 if i == 0 else enc[INPUT[i]][0]
        bias = np.round(b.astype(np.float64) / (in_scale * s.astype(np.float64))).astype(np.int64)
        assert np.abs(bias).max() < 2 ** 31, name
        lines += [f"w {name} " + " ".join(repr(float(x)) for x in s), f"v {name} " + " ".join(map(str, v.ravel())),
                  f"b {name} " + " ".join(map(str, bias))]
    return "\n".join(lines) + "\n"


def picture(ans, chroma):
    """The 1080p picture from an 8-bit answer [H, W, 4], as artcnn_int8.py makes it (depth to space, Mitchell from 1440p)."""
    x = ans.astype(np.float32) / 255
    h, w, _ = x.shape
    up = np.empty((2 * h, 2 * w), np.float32)
    for i in range(4):
        up[i // 2::2, i % 2::2] = x[..., i]
    if up.shape != (1080, 1920):
        up = sim.resize(up, 1080, 1920)
    _, cb, cr = sim.ycbcr(sim.load(chroma))
    return Image.fromarray(np.round(np.clip(sim.rgb(up, cb, cr), 0, 1) * 255).astype(np.uint8))


def write(a):
    layers = sim.parse(a.glsl.read_text(encoding="utf-8"))
    q = calibrate(layers, a.dump, a.calib, a.pct)
    dev, want = a.out / "device", a.out / "want"
    (dev / "in").mkdir(parents=True, exist_ok=True)
    want.mkdir(parents=True, exist_ok=True)
    (dev / "quant.txt").write_text(quant_text(layers, q), encoding="ascii", newline="\n")
    (dev / "plan.txt").write_text("\n".join(PLAN + ["out c6"]) + "\n", encoding="ascii", newline="\n")
    (dev / "plan_all.txt").write_text("\n".join(PLAN + [f"out {t}" for t in TENSORS]) + "\n", encoding="ascii", newline="\n")
    first, last = (int(v) for v in a.frames.split(":"))
    frames, shape = [], None
    if a.pictures:
        a.pictures.mkdir(parents=True, exist_ok=True)
    for sc in a.scenes:
        for t in range(first, last + 1):
            src = a.dump / f"{sc}_{t:02d}_in.ppm"
            if not src.exists():
                break
            y, _, _ = sim.ycbcr(sim.load(src))
            y8 = np.round(y * 255)
            inp = np.zeros(y.shape + (4,), np.uint8)
            inp[..., 0] = y8
            name = f"{sc}_{t:02d}"
            inp.tofile(dev / "in" / f"{name}.raw")
            rec = {}

            def record(n, v):
                s, z = grid(q, n)
                rec[NAMES.get(n, n)] = np.clip(np.round(v / s) + z, 0, 255).astype(np.uint8)
                return q(n, v)

            _, ans = sim.forward(layers, y8 / 255, record if name == a.layers else q)
            ans8 = np.round(ans * 255).astype(np.uint8)
            ans8.tofile(want / f"{name}.raw")
            if name == a.layers:
                rec["c6"] = ans8
                (a.out / "want_layers").mkdir(exist_ok=True)
                for n in TENSORS:
                    rec[n].tofile(a.out / "want_layers" / f"{n}.raw")
            if a.pictures:
                picture(ans8, a.chroma / f"{name}.png").save(a.pictures / f"{name}.png")
            frames.append(name)
            shape = ans8.shape
        print(sc, "written", flush=True)
    lines = [f"in8:=in/{f}.raw" for f in frames]
    (dev / "input_list.txt").write_text("\n".join(lines + lines[:1]) + "\n", encoding="ascii", newline="\n")
    (dev / "input_one.txt").write_text(f"in8:=in/{a.layers or frames[0]}.raw\n", encoding="ascii", newline="\n")
    (a.out / "frames.txt").write_text("\n".join(frames) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({"frames": len(frames), "answer": list(shape), "ranges": {NAMES.get(n, n): [round(q.lo[n], 4), round(q.hi[n], 4)] for n in q.lo}}))


class Diff:
    """Per channel: the largest difference, the signed sum, and how many values are off by more than 1, 2 and 8 levels."""

    def __init__(self, c):
        self.max, self.sum, self.n = np.zeros(c, int), np.zeros(c), 0
        self.over = {k: np.zeros(c) for k in (0, 1, 2, 8)}

    def add(self, got, want):
        d = got.astype(np.int16) - want.astype(np.int16)
        flat = d.reshape(-1, d.shape[-1])
        self.max = np.maximum(self.max, np.abs(flat).max(axis=0))
        self.sum += flat.sum(axis=0)
        self.n += flat.shape[0]
        for k in self.over:
            self.over[k] += (np.abs(flat) > k).sum(axis=0)

    def report(self):
        return {"largest": self.max.tolist(), "signed_mean": np.round(self.sum / self.n, 4).tolist(),
                **{f"pct_over_{k}": np.round(100 * self.over[k] / self.n, 4).tolist() for k in self.over}}

    def passes(self, gate=False):
        if gate:
            return bool((100 * self.over[8] / self.n < 5).all())
        return bool((np.abs(self.sum / self.n) <= 0.25).all() and (100 * self.over[2] / self.n < 0.5).all())


def shift_test(got, want):
    """Mean absolute difference with numpy's answer as it is and moved one pixel each way: a layout fault prefers a shift."""
    g, w = got.astype(np.float32), want.astype(np.float32)
    out = {}
    for name, (dy, dx) in {"none": (0, 0), "right": (0, 1), "left": (0, -1), "down": (1, 0), "up": (-1, 0)}.items():
        out[name] = round(float(np.abs(g[2:-2, 2:-2] - np.roll(w, (dy, dx), axis=(0, 1))[2:-2, 2:-2]).mean()), 4)
    return out


def judge(a):
    frames = (a.out / "frames.txt").read_text(encoding="ascii").split()
    if a.only:                                          # one frame, run alone (Result_0)
        frames = [a.only]
    want0 = np.fromfile(a.out / "want" / f"{frames[0]}.raw", np.uint8)
    h = {960 * 540 * 4: 540, 1280 * 720 * 4: 720}[want0.size]
    shape = (h, h * 16 // 9, 4)
    diff = Diff(4)
    if a.pictures:
        a.pictures.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(frames):
        got = np.fromfile(a.results / f"Result_{i}" / "c6_native.raw", np.uint8).reshape(shape)
        want = np.fromfile(a.out / "want" / f"{f}.raw", np.uint8).reshape(shape)
        diff.add(got, want)
        if i == 0:
            shifts = shift_test(got, want)
        if a.pictures:
            picture(got, a.chroma / f"{f}.png").save(a.pictures / f"{f}.png")
    again = a.results / f"Result_{len(frames)}" / "c6_native.raw"
    same = None
    if not a.only and again.exists():
        same = again.read_bytes() == (a.results / "Result_0" / "c6_native.raw").read_bytes()
    ok = diff.passes(a.gate)
    print(json.dumps({"frames": len(frames), "size": list(shape), **diff.report(), "shift_test_frame0": shifts,
                      "repeat_identical": same, "gate" if a.gate else "pass": ok}))
    return 0 if ok and same is not False else 2


def layers(a):
    frame = (a.out / "device" / "input_one.txt").read_text(encoding="ascii").strip().split("/")[-1][:-4]
    report = {"frame": frame}
    for n in TENSORS:
        want = np.fromfile(a.out / "want_layers" / f"{n}.raw", np.uint8)
        got = np.fromfile(a.results / "Result_0" / f"{n}_native.raw", np.uint8)
        if got.size != want.size:
            report[n] = f"{got.size} bytes, expected {want.size}"
            continue
        c = 4 if n == "c6" else 16
        d = Diff(c)
        d.add(got.reshape(-1, c), want.reshape(-1, c))
        r = d.report()
        report[n] = {"largest": max(r["largest"]), "worst_signed_mean": max(r["signed_mean"], key=abs),
                     "pct_over_0": round(float(np.mean(r["pct_over_0"])), 4), "pct_over_1": round(float(np.mean(r["pct_over_1"])), 4),
                     "pct_over_2": round(float(np.mean(r["pct_over_2"])), 4)}
    print(json.dumps(report))
    return 0


def check(a):
    """Each layer of the NPU's run alone in numpy, fed the NPU's own input tensor (the layers run), against the NPU's output:
    rounding alone gives at most one level; a lane or layout fault gives more, at fixed channels or positions."""
    act, wsc, val, bia = {}, {}, {}, {}
    for line in (a.out / "device" / "quant.txt").read_text(encoding="ascii").splitlines():
        p = line.split()
        if not p or p[0].startswith("#"):
            continue
        if p[0] == "act":
            act[p[1]] = (float(p[2]), int(p[3]))
        else:
            {"w": wsc, "v": val, "b": bia}[p[0]][p[1]] = np.array(p[2:], np.float64 if p[0] == "w" else np.int64)
    frame = (a.out / "device" / "input_one.txt").read_text(encoding="ascii").strip().split("/")[-1][:-4]
    in8 = np.fromfile(a.out / "device" / "in" / f"{frame}.raw", np.uint8)
    h = {960 * 540 * 4: 540, 1280 * 720 * 4: 720}[in8.size]
    w = h * 16 // 9

    def tensor(n, c):
        return in8.reshape(h, w, 4) if n == "in8" else np.fromfile(a.results / "Result_0" / f"{n}_native.raw", np.uint8).reshape(h, w, c)

    def real(n, q):
        s, o = act[n]
        return (q.astype(np.float64) + o) * s

    def requant(n, x):
        s, o = act[n]
        return np.clip(np.round(x / s) - o, 0, 255)

    def conv(x, name, src, cin, cout):
        wt = val[name].reshape(3, 3, cin, cout) * wsc[name]
        y = np.broadcast_to(bia[name] * act[src][0] * wsc[name], (h, w, cout)).copy()
        pad = np.zeros((h + 2, w + 2, cin))
        pad[1:-1, 1:-1] = x
        for ky in range(3):
            for kx in range(3):
                y += pad[ky:ky + h, kx:kx + w].reshape(-1, cin).dot(wt[ky, kx]).reshape(h, w, cout)
        return y

    report, worst = {"frame": frame}, 0
    for name in TENSORS:
        cout = 4 if name == "c6" else 16
        if name == "s":
            want = requant("s", real("c5", tensor("c5", 16)) + real("c0", tensor("c0", 16)))
        else:
            src = INPUT[int(name[1:])]
            cin = 4 if src == "in8" else 16
            want = requant(name, conv(real(src, tensor(src, cin)), name, src, cin, cout))
        d = np.abs(tensor(name, cout).astype(np.float64) - want)
        worst = max(worst, int(d.max()))
        report[name] = {"largest": int(d.max()), "pct_off_by_1": round(float(100 * (d == 1).mean()), 3), "over_1": int((d > 1).sum())}
    report["largest_any_layer"] = worst
    print(json.dumps(report))
    return 0 if worst <= 1 else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("glsl", type=Path)
    w.add_argument("dump", type=Path)
    w.add_argument("out", type=Path)
    w.add_argument("--pct", type=float, default=99.99)
    w.add_argument("--calib", default="0:19,1:29,2:19,3:29")
    w.add_argument("--scenes", default="0123")
    w.add_argument("--frames", default=f"{sim.FIRST}:{sim.LAST}")
    w.add_argument("--layers", default="3_30", help="the frame whose every tensor is kept (scene_frame)")
    for p in (w, j := sub.add_parser("judge")):
        p.add_argument("--pictures", type=Path)
        p.add_argument("--chroma", type=Path)
    j.add_argument("out", type=Path)
    j.add_argument("results", type=Path)
    j.add_argument("--only", help="judge one frame (scene_frame), the only one the run had")
    j.add_argument("--gate", action="store_true")
    for name in ("layers", "check"):
        p = sub.add_parser(name)
        p.add_argument("out", type=Path)
        p.add_argument("results", type=Path)
    a = ap.parse_args()
    if getattr(a, "pictures", None) and not a.chroma:
        ap.error("--pictures needs --chroma")
    if a.cmd == "write":
        write(a)
        return 0
    return {"judge": judge, "layers": layers, "check": check}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
