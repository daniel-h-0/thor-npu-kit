# SPDX-License-Identifier: GPL-3.0-or-later
"""ArtCNN C4F16 (an mpv shader, MIT) rebuilt from its weights, in floating point and as the NPU would run it in 8 bits, on the
lab's pictures (a ray-traced test scene whose true 1080p picture is known; the lab is not part of this kit), writing 1080p results
to be scored against that truth.
  artcnn_int8.py <ArtCNN_C4F16.glsl> <dump folder> <results folder> --chroma <spline36 results> [--int8] [--a16]
                 [--pct 99.99] [--merge] [--scenes 0123] [--frames 19:39] [--calib "0:19,1:29,2:19,3:29"] [--colour catrom] [--raw <folder>]
The network works on brightness only (BT.709, full range, as libplacebo receives it); colour comes from the spline36 results
of the same input (only their Cb and Cr are kept), or with --colour catrom (bilinear) from a Catmull-Rom (bilinear) resize of the
input itself, as the lab's GPU upscaling pass does. From 720p the network's 1440p brightness is brought to
1080p with Mitchell in gamma light, as the lab's libplacebo runs were. --int8: weights 8-bit per output channel, every activation 8-bit with a range measured on the
--calib frames (what the HTP's fast path does; rounding as numpy rounds, not bit-exact to the HTP). --a16: activations 16-bit instead.
--pct: each range from that percentile instead of the extremes (99.99 kept 8 bits about 0.1 dB from floating point). --merge: the skip
inside the sixth convolution (slower on the NPU, kept for the record).
Run with py -3 -I -X utf8 (the shader file is downloaded data, only parsed here).
"""
import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image

FIRST, LAST = 19, 39
KR, KB = 0.2126, 0.0722          # BT.709


def parse(glsl: str):
    """Seven convolutions: (weights [3, 3, cin, cout], bias [cout], relu)."""
    layers = []
    for p in glsl.split("//!DESC")[1:]:
        name = p.splitlines()[0]
        if "Depth-To-Space" in name:
            continue
        bias = {int(k): [float(v) for v in vals.split(",")] for k, vals in re.findall(r"V4 result(\d) = V4\(([^)]*)\)", p)}
        cout = 4 * len(bias)
        b = np.array(sum((bias[k] for k in sorted(bias)), []), np.float32)
        terms = re.findall(r"result(\d) \+= (V4|M4)\(([^)]*)\) \* inp_(\d+)_(\d)_(\d);", p)
        cin = 4 * (1 + max(int(t[3]) for t in terms)) if terms[0][1] == "M4" else 1
        w = np.zeros((3, 3, cin, cout), np.float32)
        for res, kind, vals, c, x, y in terms:
            v = [float(s) for s in vals.split(",")]
            res, c, x, y = int(res), int(c), int(x), int(y)
            if kind == "V4":                     # one input channel, four outputs
                w[y, x, 0, res * 4:res * 4 + 4] += v
            else:                                # GLSL matrices are column-major: column j multiplies input component j
                for j in range(4):
                    w[y, x, c * 4 + j, res * 4:res * 4 + 4] += v[j * 4:j * 4 + 4]
        layers.append((w, b, "max(result" in p))
    assert len(layers) == 7, len(layers)
    return layers


def conv(x, w, b):
    h, wd, cin = x.shape
    pad = np.zeros((h + 2, wd + 2, cin), np.float32)
    pad[1:-1, 1:-1] = x
    y = np.broadcast_to(b, (h, wd, b.size)).copy()
    for ky in range(3):
        for kx in range(3):
            y += pad[ky:ky + h, kx:kx + wd].reshape(-1, cin).dot(w[ky, kx]).reshape(h, wd, -1)
    return y


class Quant:
    """Fake quantisation: values snapped to a grid of 2^bits steps over a measured range (the HTP's asymmetric unsigned encoding)."""

    def __init__(self, bits, pct=100.0):
        self.bits, self.pct, self.lo, self.hi = bits, pct, {}, {}

    def observe(self, name, x):
        lo, hi = (float(x.min()), float(x.max())) if self.pct >= 100 else np.percentile(x, (100 - self.pct, self.pct))
        self.lo[name] = min(self.lo.get(name, 0.0), float(lo))
        self.hi[name] = max(self.hi.get(name, 0.0), float(hi))

    def __call__(self, name, x):
        steps = 2 ** self.bits - 1
        s = (self.hi[name] - self.lo[name]) / steps
        z = np.round(-self.lo[name] / s)
        return ((np.clip(np.round(x / s) + z, 0, steps) - z) * s).astype(np.float32)


def wq(w):
    """Weights to 8 bits, symmetric, one scale an output channel."""
    s = np.abs(w).reshape(-1, w.shape[-1]).max(axis=0) / 127
    return (np.clip(np.round(w / s), -127, 127) * s).astype(np.float32)


def forward(layers, y, q=None, observe=None, merge=False):
    """y: brightness [H, W] in 0..1. Returns the doubled brightness [2H, 2W]. merge: the skip computed inside the sixth
    convolution (it reads c4 and the input: conv2d_5(c4) + conv2d(in), one rounding), as the lab's merged plan runs it."""
    act = (lambda n, v: q(n, v)) if q else (lambda n, v: v)
    x = act("in", y[..., None])
    inp = x
    if observe:
        observe("in", x)
    keep = None
    for i, (w, b, relu) in enumerate(layers[:6]):
        if merge and i == 5:                       # one weight tensor on the NPU, so one 8-bit scale an output channel for both parts
            w0, b0, _ = layers[0]
            wc = np.concatenate([w, w0], axis=2)
            wc = wq(wc) if q else wc
            x = conv(np.concatenate([x, inp], axis=2), wc, b + b0)
        else:
            x = conv(x, wq(w) if q else w, b)
        if relu:
            x = np.maximum(x, 0)
        if observe:
            observe(f"c{i}", x)
        x = act(f"c{i}", x)
        if i == 0:
            keep = x
    if not merge:
        x = x + keep                               # conv2d_5 + conv2d, as Conv2D-6 reads them
        if observe:
            observe("sum", x)
        x = act("sum", x)
    w, b, _ = layers[6]
    x = conv(x, wq(w) if q else w, b)
    x = np.clip(x, 0, 1)                           # the output is the picture's brightness: an 8-bit output needs no measured range
    if q:
        x = (np.round(x * 255) / 255).astype(np.float32)
    h, wd, _ = x.shape
    out = np.empty((2 * h, 2 * wd), np.float32)    # depth to space: channel i0.y * 2 + i0.x
    for i in range(4):
        out[i // 2::2, i % 2::2] = x[..., i]
    return out, x                                  # x: the network's answer as the NPU hands it back, [H, W, 4]


def cubic(b, c):
    """The cubic family (Mitchell-Netravali B, C): Mitchell is 1/3, 1/3; Catmull-Rom 0, 1/2."""
    def k(t):
        t = np.abs(t)
        return np.where(t < 1, ((12 - 9 * b - 6 * c) * t ** 3 + (-18 + 12 * b + 6 * c) * t ** 2 + (6 - 2 * b)) / 6,
                        np.where(t < 2, ((-b - 6 * c) * t ** 3 + (6 * b + 30 * c) * t ** 2 + (-12 * b - 48 * c) * t + (8 * b + 24 * c)) / 6, 0))
    return k


MITCHELL, CATROM = cubic(1 / 3, 1 / 3), cubic(0, 1 / 2)


def BILINEAR(t):
    return np.maximum(0, 1 - np.abs(t))


def resize(a, oh, ow, k=MITCHELL):
    """Separable resize, the kernel widened for a downscale, pixel centres aligned, taps outside the picture dropped (gamma light)."""
    def matrix(n, m):
        scale = n / m
        centre = (np.arange(m) + 0.5) * scale - 0.5
        src = np.arange(n)
        wts = k((src[None, :] - centre[:, None]) / max(scale, 1.0))
        return (wts / wts.sum(axis=1, keepdims=True)).astype(np.float32)

    my, mx = matrix(a.shape[0], oh), matrix(a.shape[1], ow)
    if a.ndim == 2:
        return my.dot(a).dot(mx.T)
    return np.stack([my.dot(a[..., c]).dot(mx.T) for c in range(a.shape[2])], axis=-1)


def ycbcr(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = KR * r + (1 - KR - KB) * g + KB * b
    return y, (b - y) / (2 * (1 - KB)), (r - y) / (2 * (1 - KR))


def rgb(y, cb, cr):
    r = y + 2 * (1 - KR) * cr
    b = y + 2 * (1 - KB) * cb
    g = (y - KR * r - KB * b) / (1 - KR - KB)
    return np.stack([r, g, b], axis=-1)


def load(p):
    return np.asarray(Image.open(p).convert("RGB")).astype(np.float32) / 255


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glsl", type=Path)
    ap.add_argument("dump", type=Path)
    ap.add_argument("results", type=Path)
    ap.add_argument("--chroma", type=Path, help="spline36 results of the same pictures (their colour is kept); needed with --colour spline36")
    ap.add_argument("--colour", choices=("spline36", "catrom", "bilinear"), default="spline36",
                    help="catrom or bilinear: that resize of the input picture itself, as aa_times' last pass (nn_upscale.glsl) does on the GPU")
    ap.add_argument("--frames", default=f"{FIRST}:{LAST}", help="first:last frame of each scene")
    ap.add_argument("--raw", type=Path, help="also write, for aa_times to check its last pass: <s>_<t>_in.rgba (the input), "
                                             "<s>_<t>_nn.rgba (the network's 8-bit answer, H x W x 4) and <s>_<t>_y.gray (the 1080p brightness, 8-bit)")
    ap.add_argument("--int8", action="store_true")
    ap.add_argument("--a16", action="store_true")
    ap.add_argument("--scenes", default="0123")
    ap.add_argument("--calib", default="0:19,1:29,2:19,3:29")
    ap.add_argument("--pct", type=float, default=100.0, help="activation ranges from this percentile (100: the whole range)")
    ap.add_argument("--merge", action="store_true", help="the skip inside the sixth convolution")
    a = ap.parse_args()
    layers = parse(a.glsl.read_text(encoding="utf-8"))
    a.results.mkdir(parents=True, exist_ok=True)
    q = None
    if a.int8 or a.a16:
        q = Quant(16 if a.a16 else 8, a.pct)
        for item in a.calib.split(","):
            sc, t = item.split(":")
            y, _, _ = ycbcr(load(a.dump / f"{sc}_{int(t):02d}_in.ppm"))
            forward(layers, np.round(y * 255) / 255, observe=q.observe, merge=a.merge)      # ranges only
        q.lo["in"], q.hi["in"] = 0.0, 1.0          # the input is the GPU's 8-bit brightness: 0..1 in 255 steps, fixed, never clipped
        print("ranges:", {n: (round(q.lo[n], 3), round(q.hi[n], 3)) for n in q.lo})
    if a.colour == "spline36" and not a.chroma:
        ap.error("--colour spline36 needs --chroma")
    if a.raw:
        a.raw.mkdir(parents=True, exist_ok=True)
    first, last = (int(v) for v in a.frames.split(":"))
    for sc in a.scenes:
        for t in range(first, last + 1):
            src = a.dump / f"{sc}_{t:02d}_in.ppm"
            if not src.exists():
                break
            pic = load(src)
            y, _, _ = ycbcr(pic)
            if q:
                y = np.round(y * 255) / 255        # the GPU hands the NPU 8-bit brightness
            up, ans = forward(layers, y, q, merge=a.merge)
            if up.shape != (1080, 1920):
                up = resize(up, 1080, 1920)
            if a.colour != "spline36":
                _, cb, cr = ycbcr(resize(pic, 1080, 1920, CATROM if a.colour == "catrom" else BILINEAR))
            else:
                _, cb, cr = ycbcr(load(a.chroma / f"{sc}_{t:02d}.png"))
            out = np.clip(rgb(up, cb, cr), 0, 1)
            if a.raw:
                rgba = np.concatenate([np.round(pic * 255), np.full(pic.shape[:2] + (1,), 255.0)], axis=2)
                (a.raw / f"{sc}_{t:02d}_in.rgba").write_bytes(rgba.astype(np.uint8).tobytes())
                (a.raw / f"{sc}_{t:02d}_nn.rgba").write_bytes(np.round(ans * 255).astype(np.uint8).tobytes())
                (a.raw / f"{sc}_{t:02d}_y.gray").write_bytes(np.round(np.clip(up, 0, 1) * 255).astype(np.uint8).tobytes())
            Image.fromarray(np.round(out * 255).astype(np.uint8)).save(a.results / f"{sc}_{t:02d}.png")
        print(sc, "done", flush=True)


if __name__ == "__main__":
    main()
