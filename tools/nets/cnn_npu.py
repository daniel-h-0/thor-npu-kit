# SPDX-License-Identifier: GPL-3.0-or-later
"""A live-viewer network (a .cnn from cnn_export.py or zoo_export.py: convolutions with no activation, ReLU, PReLU or
Hardtanh(0, 1), and sums; the answer a last convolution or a sum of 4 channels) with its own 8-bit
weights on the Thor's NPU (an NPU model runner's plan mode with its own 8-bit numbers: the lab's, not part of this kit), to see how a network wider than 16 channels fails
on this unit's tensor processor in a real picture (docs/FINDINGS.md, "What the tests measure"; the rule the lab found: in a convolution, an input byte of channel 7 mod 8
whose bits 5 and 6 differ sometimes enters its products with output channels 16-31 mod 32 with both replaced by their AND, at
output pixels of row 6 mod 8 and one column), or how a 16-channel one does (FSRCNNX 16-0-4-1, a stand-in for ArtCNN C4F16 in the
NPU upscaler). artcnn_npu.py does this for ArtCNN C4F16 alone; this takes any such .cnn.
  cnn_npu.py write <net.cnn> <dump folder> <round folder> [--pct 99.99] [--calib 0:19,1:29,2:19,3:29] [--frames 0123:19:39:10]
                   [--layers 3_30] [--reruns 20] [--read-back N] [--guard 7,15,23,31] [--mask] [--grid <net.grid.json>]
  cnn_npu.py proof <round folder> <stem>
  cnn_npu.py judge <round folder> <pulled folder> <stem> [--dump <dump folder>]
  cnn_npu.py check <device folder with quant.txt and plan_all.txt> <in8.raw> <folder of <tensor>_native.raw> <height> <width>
  cnn_npu.py inject <round folder> <stem> <fault model.json> [--runs 20] [--seed 1] [--name inject]
  cnn_npu.py explain <round folder> <pulled folder> <stem> <fault model.json> [--draws 5] [--control 3] [--min-eq 6]
PReLU (2026-12-05): its slopes in 8 bits, one encoding a layer (quant.txt's 'alpha' lines, which the lab's runner reads), and
numpy's 8-bit network uses the same 8-bit slopes. It is an operation new to the real-weights path, so proof writes, beside a written
network with PReLU, the stem <stem>_prelu: for each PReLU layer of the network, a 1x1 convolution that copies the brightness byte
exactly into 16 channels in that layer's input encoding, then that layer's PReLU (its slopes, its output encoding), on the frame
'ramp' (every byte value about 2,000 times a channel); judge on that stem checks every tensor within one level (check), and the
network is not built on unless it passes. (Older sim-only folders' 'a' lines, float slopes, are still read, by inject.)
--grid (write): the network's weights were trained on an 8-bit grid (zoo_export.py's .grid.json: AIMET's scale of each output channel
of the convolutions that keep it). Such a channel keeps its integers and AIMET's scale in 8 bits wherever they fit -128..127, instead
of one scale from its largest weight (which rounds them again, by up to half a step); a channel whose integers do not fit, or a
convolution not listed, gets that scale as before. A listed channel whose weights are not integers of its scale is an error. The
round's meta.json says which channels kept it ("grid").
--mask (write): the faulty products' weights zeroed, layout unchanged, not retrained (the stem gets _mask). explain fits the rule
to every convolution read back, at its faulty lane, against a control channel class: which pixels go wrong with and without
exposed bytes, the mean change of an exposed byte by its bits 6 and 5 (so the share failing), a per-pixel greedy fit, and the
rule simulated on the NPU's own input against the NPU (explain_layer; round/<stem>/explain.json).
write, for one network (several can share a round folder; the frames must be the same; --read-back N: plan_all.txt reads back
only the first N tensors and the answer, for a deep wide network; --guard: the channel offsets given, mod 32, idle in every tensor
wider than 16 channels (zero weights in and out, the stem gets _guard), so that a fault in those lanes is read by nobody):
- round/device/in/<frame>/in8.raw, the NPU's input (8-bit brightness and three zero channels, as the lab's runner reads it), shared
  by every network of the round, and round/device/frames.txt;
- round/device/<stem>/: quant.txt (ranges calibrated as artcnn_npu.py calibrates them: the float network on the --calib frames,
  each range from the --pct percentile and holding 0, the input 0..1, the answer 0..1 in 255 steps; weights 8 bits, one scale an
  output channel; the bias in units of input scale times weight scale), plan.txt (the answer only), plan_all.txt (every tensor);
- round/<stem>/: meta.json (the plan, sizes, the frames, the brightness PSNR of numpy's 8-bit network and of the float network
  against the truth, per frame) and want/<frame>.raw (numpy's 8-bit answer, H x W x 4).
The float network pads with zeros, as the NPU does (C4F64_Test was trained with edge-repeat padding: its border differs a little).
judge reads pulled/<stem>/ as the lab's on-device round leaves it: one/<tensor>_native.raw (every tensor of the --layers frame), rerun/
<answer>_native_<i>.raw (one graph run --reruns times on that frame), frames/<frame>/<answer>_native.raw, and time.json. It writes
round/<stem>/judge.json and pictures in round/<stem>/pictures/:
- layers: each layer run alone in numpy on the NPU's own input tensor (check): rounding alone stays within one level; every byte
  more than one level off is a fault, with its lane (channel, column mod 8, row mod 8), its crouton offset ((row mod 8) * 256 +
  (column mod 8) * 32 + channel mod 32, the HTP's 8 x 8 x 32 chunks), its difference, whether the bit rule explains it (a right
  value within one level whose bits 5 and 6 differ, with both cleared), and how many bytes of its lane could fail at all;
- rerun: the answers of one graph against each other (rounding is the same every time, so whatever differs is the fault): how many
  values change and by how much, the largest spread of one value, where the changed pixels sit (column and row mod 8 at the
  network's input size), a picture of the spread and of the worst place;
- frames: every frame's answer against numpy's 8-bit answer and the brightness PSNR of its 1080p picture against the truth.
check is judge's layers step alone, driven by any plan_all.txt and quant.txt (so artcnn_npu.py's C4F16 rounds can be read again).
Run with py -3 -I -X utf8 (the .cnn files come from downloaded shaders; only their numbers are read here).
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artcnn_int8 as sim  # noqa: E402
import cnn_plan  # noqa: E402

IN = "in8"


# ---- the network ---------------------------------------------------------------------------------------------------------------

def network(path):
    """The .cnn as nodes: conv (name, src, k, cout, relu, w [k, k, cin, cout] float32, b), add (name, a, b, relu) and prelu (name,
    src, alpha: one slope a channel); the answer's name. An identity convolution with a ReLU on a sum that nothing else reads (the
    carrier zoo_export.py writes for XLSR's ReLU after its sum) becomes that sum's ReLU: its encoding starts at 0, as a
    convolution's ReLU does, so the sum saturates at the floor (on the HTP and in net.c alike) and no layer is spent on it."""
    ops, out = cnn_plan.read_cnn(path)
    readers = {}
    for op in ops:
        for s in ((op["a"], op["b"]) if op["type"] == cnn_plan.ADD else (op["src"],)):
            readers[s] = readers.get(s, 0) + 1
    name, nodes = {0: IN}, []
    for i, op in enumerate(ops):
        t = i + 1
        if op["type"] == cnn_plan.ADD:
            nodes.append(dict(kind="add", name=f"a{t}", a=name[op["a"]], b=name[op["b"]], relu=False))
            name[t] = f"a{t}"
            continue
        if (cnn_plan.identity(op) and op["act"] == cnn_plan.RELU and nodes and nodes[-1]["kind"] == "add"
                and nodes[-1]["name"] == name[op["src"]] and readers[op["src"]] == 1 and out != op["src"] - 1):
            nodes[-1]["relu"] = True
            name[t] = name[op["src"]]
            continue
        if cnn_plan.identity(op) and op["act"] in (cnn_plan.NONE, cnn_plan.PRELU):   # cnn_export.py's carrier of a PReLU after a sum
            if op["act"] == cnn_plan.PRELU:
                nodes.append(dict(kind="prelu", name=f"p{t}", src=name[op["src"]], alpha=op["alpha"].astype(np.float32)))
                name[t] = f"p{t}"
            else:
                name[t] = name[op["src"]]
            continue
        w = op["w"].astype(np.float32)
        if op["src"] == 0:                                # the NPU's input: brightness, then three zero channels
            if w.shape[2] != 1:
                raise SystemExit(f"{path.name}: the first convolution reads {w.shape[2]} channels, not the brightness alone")
            w = np.concatenate([w, np.zeros(w.shape[:2] + (3, w.shape[3]), np.float32)], axis=2)
        nodes.append(dict(kind="conv", name=f"c{t}", src=name[op["src"]], k=op["k"], cout=op["cout"],
                          relu=op["act"] in (cnn_plan.RELU, cnn_plan.HTANH), clip=op["act"] == cnn_plan.HTANH,
                          w=w, b=op["bias"].astype(np.float32)))
        name[t] = f"c{t}"
        if op["act"] == cnn_plan.PRELU:
            nodes.append(dict(kind="prelu", name=f"p{t}", src=f"c{t}", alpha=op["alpha"].astype(np.float32)))
            name[t] = f"p{t}"
    final = name[out + 1]
    if nodes[-1]["name"] != final or nodes[-1]["kind"] not in ("conv", "add") or channels(nodes)[final] != 4:
        raise SystemExit(f"{path.name}: the answer is not a last convolution or sum of 4 channels (2x2 brightness)")
    return nodes, final


def guard(nodes, offsets):
    """The network with every tensor wider than 16 channels laid out around the faulty lanes: the channel offsets (mod 32, the HTP's
    chunk) in offsets hold idle channels, zero weights in and out, and the real channels fill the other slots in order (32 channels
    with offsets 7, 15, 23 and 31 idle take 36 slots). Round A (2026-12-06) found the fault in the product of an input
    channel 7 mod 8 with an output channel 16-31 mod 32: with those input slots idle, every such product has a zero weight. Same
    answer, same numbers: a guarded tensor carries its real channels ('real'), and write calibrates its range on those alone
    (before 2026-12-08 the idle zeros were counted, harmless only where every guarded range is pinned, as QuickSRNet's 0..1 are).
    A tensor of 16 channels or fewer is laid out too where a convolution whose layout reaches past 16 channels reads it (since
    2026-12-08: XLSR's c11 reads the 16-wide c1 into 36 slots, and c1's channels 7 and 15 met outputs 16-31 there, the one faulty
    layer of the first xlsr-guard). That holds to a fixpoint (a narrow tensor laid out may itself reach past 16), and a sum's or a
    PReLU's tensors share one layout. Where no such convolution exists, every layout is what it was before."""
    def layout(c, narrow_too=False):
        if c <= 16 and not narrow_too:
            return list(range(c)), c
        m, s = [], 0
        while len(m) < c:
            if s % 32 not in offsets:
                m.append(s)
            s += 1
        return m, s
    root = {IN: IN}                                       # one layout per class: a PReLU keeps its source's, a sum its operands'

    def find(t):
        while root[t] != t:
            t = root[t]
        return t
    for n in nodes:
        root[n["name"]] = n["name"]
        if n["kind"] != "conv":
            for s in inputs_of(n):
                root[find(s)] = n["name"]
    narrow = set()                                        # the classes laid out at 16 channels or fewer
    while True:
        more = {find(n["src"]) for n in nodes
                if n["kind"] == "conv" and layout(n["cout"], find(n["name"]) in narrow)[1] > 16} - narrow
        if not more:
            break
        narrow |= more
    if find(IN) in narrow and layout(4, True)[1] != 4:
        raise SystemExit(f"the guard's offsets {sorted(offsets)} would need a layout of the input itself")
    lay, out = {IN: (list(range(4)), 4)}, []
    for n in nodes:
        n = dict(n)
        if n["kind"] == "conv":
            src_map, src_w = lay[n["src"]]
            dst_map, dst_w = layout(n["cout"], find(n["name"]) in narrow)
            k = n["k"]
            w = np.zeros((k, k, src_w, dst_w), np.float32)
            w[np.ix_(range(k), range(k), src_map, dst_map)] = n["w"]
            b = np.zeros(dst_w, np.float32)
            b[dst_map] = n["b"]
            n.update(w=w, b=b, cout=dst_w)
            if "grid" in n:                               # (an idle channel has no grid: its weights are all zero)
                g = np.full(dst_w, np.nan)
                g[dst_map] = n["grid"]
                n["grid"] = g
            lay[n["name"]] = (dst_map, dst_w)
            if len(dst_map) < dst_w:                      # write calibrates on these channels only: the idle ones' zeros would pull a
                n["real"] = dst_map                       # percentile range in (XLSR's by 1 to 4 %), a different network in 8 bits
        elif n["kind"] == "add":
            if lay[n["a"]] != lay[n["b"]]:
                raise SystemExit(f"{n['name']}: a sum of two layouts")
            lay[n["name"]] = lay[n["a"]]
        else:
            m, wd = lay[n["src"]]
            alpha = np.ones(wd, np.float32)
            alpha[m] = n["alpha"]
            n["alpha"] = alpha
            lay[n["name"]] = (m, wd)
        if n["kind"] != "conv" and len(lay[n["name"]][0]) < lay[n["name"]][1]:
            n["real"] = lay[n["name"]][0]
        out.append(n)
    bad = exposed(out, offsets)
    if bad:
        raise SystemExit(f"the guard left faulty products: {bad}")
    return out


def exposed(nodes, offsets, out_from=16):
    """The guard's promise, read off the weights: in every convolution with an output channel at offset out_from or more in its chunk of
    32, each input channel at an offset in offsets (mod 32) has zero weights to those outputs. Returns [(layer, input channel), ...]
    that break it (empty for a guarded network; an unguarded wide one lists its every exposed input)."""
    bad = []
    for n in nodes:
        if n["kind"] != "conv":
            continue
        outs = [o for o in range(n["w"].shape[3]) if o % 32 >= out_from]
        if not outs:
            continue
        for s in range(n["w"].shape[2]):
            if s % 32 in offsets and np.any(n["w"][:, :, s, outs]):
                bad.append((n["name"], s))
    return bad


def plan_lines(nodes):
    return [f"conv {n['name']} {n['src']} {n['k']} 1 {n['cout']}" if n["kind"] == "conv" else
            f"prelu {n['name']} {n['src']}" if n["kind"] == "prelu" else f"add {n['name']} {n['a']} {n['b']}" for n in nodes]


def inputs_of(n):
    return [n["a"], n["b"]] if n["kind"] == "add" else [n["src"]]


def channels(nodes):
    c = {IN: 4}
    for n in nodes:
        c[n["name"]] = n["cout"] if n["kind"] == "conv" else c[inputs_of(n)[0]]
    return c


def conv(x, w, b):
    """Zero-padded k x k convolution, float32: x [H, W, cin], w [k, k, cin, cout], b [cout]."""
    k = w.shape[0]
    s = (k - 1) // 2
    h, wd, cin = x.shape
    pad = np.zeros((h + 2 * s, wd + 2 * s, cin), np.float32)
    pad[s:s + h, s:s + wd] = x
    y = np.empty((h * wd, w.shape[3]), np.float32)
    y[:] = b
    for ky in range(k):
        for kx in range(k):
            y += pad[ky:ky + h, kx:kx + wd].reshape(-1, cin) @ w[ky, kx]
    return y.reshape(h, wd, -1)


def run(nodes, x0, step, keep=False):
    """x0 through the nodes with step(node, {name: tensor}) -> tensor; tensors dropped after their last reader unless keep."""
    last = {}
    for i, n in enumerate(nodes):
        for s in inputs_of(n):
            last[s] = i
    t = {IN: x0}
    for i, n in enumerate(nodes):
        t[n["name"]] = step(n, t)
        if not keep:
            for s in inputs_of(n):
                if last[s] == i and s != nodes[-1]["name"]:
                    del t[s]
    return t


def float_step(n, t):
    if n["kind"] == "add":
        v = t[n["a"]] + t[n["b"]]
        return np.maximum(v, 0) if n.get("relu") else v
    if n["kind"] == "prelu":
        x = t[n["src"]]
        return np.where(x >= 0, x, n["alpha"] * x)
    v = conv(t[n["src"]], n["w"], n["b"])
    if n.get("clip"):                                    # Hardtanh(0, 1): its encoding is exactly 0..1 (write pins it)
        return np.clip(v, 0, 1)
    return np.maximum(v, 0) if n["relu"] else v


def brightness(p):
    y, _, _ = sim.ycbcr(sim.load(p))
    return y.astype(np.float32)


def four(y8):
    """8-bit brightness [H, W] -> the NPU's input [H, W, 4]."""
    x = np.zeros(y8.shape + (4,), np.uint8)
    x[..., 0] = y8
    return x


# ---- 8 bits --------------------------------------------------------------------------------------------------------------------

class Q8:
    """The 8-bit network as the plan mode builds it: enc[name] = (scale, offset), real = (q + offset) * scale; per convolution the
    integer weights v, their scales ws (one an output channel) and the integer bias."""

    def __init__(self):
        self.enc, self.v, self.ws, self.bias, self.k, self.cin, self.alpha = {IN: (1 / 255, 0)}, {}, {}, {}, {}, {}, {}
        self.alpha8 = {}      # PReLU: (scale, offset, bytes): its slopes in 8 bits as the plan mode gets them; alpha holds their values
        self.grid = {}        # from_float with node grids: {conv: [channels kept on the grid, channels listed]}

    @staticmethod
    def on_grid(w, scales, name):
        """A convolution's weights [k, k, cin, cout] in 8 bits on their training grid (scales: one an output channel, NaN for none):
        (ws, v, kept) for the channels whose weights are integers of their scale within -128..127; ws and v NaN / 0 elsewhere."""
        cout = w.shape[3]
        ws, v, kept = np.full(cout, np.nan), np.zeros(w.shape, np.int32), np.zeros(cout, bool)
        for c, s in enumerate(scales):
            if not np.isfinite(s):
                continue
            r = w[..., c].astype(np.float64) / s
            ri = np.round(r)
            if np.abs(r - ri).max() > 1e-3:
                raise SystemExit(f"{name}: channel {c}'s weights are not integers of its grid's scale {s!r}")
            if ri.min() >= -128 and ri.max() <= 127:
                ws[c], v[..., c], kept[c] = s, ri.astype(np.int32), True
        return ws, v, kept

    @staticmethod
    def keep_sums_v(w, ws, v, channels):
        """v [k, k, cin, cout] with each kernel (output channel o in channels, input channel i) re-rounded so that its taps' sum is
        within half a step of the float taps' sum: the taps with the largest rounding residue in the needed direction move one step
        (within -127..127; a tap whose float weight is 0, a mask's or the guard's, never moves). Rounding each tap alone lets a
        kernel's sum, its gain, drift by a step or more; a near-identity kernel repeated through a network compounds that (ETDS's
        picture channels: up to 2.4 % a layer). On the lab's 13 frames at 540p it gained ETDS M5C16 0.34 dB and M4C32 0.69 dB in 8
        bits, and XLSR (on its grid) 0.09. Found and measured 2026-12-07."""
        v = v.copy()
        for o in np.flatnonzero(channels):
            r = w[..., o].astype(np.float64) / float(ws[o])
            for i in range(w.shape[2]):
                n = v[:, :, i, o].astype(np.int64).ravel()
                need = int(np.round(r[:, :, i].sum())) - int(n.sum())
                if need == 0:
                    continue
                ri = r[:, :, i].ravel()
                live = np.flatnonzero(ri != 0)
                res = ri[live] - n[live]                      # > 0: rounded down
                for j in live[np.argsort(-res) if need > 0 else np.argsort(res)][:abs(need)]:
                    n[j] = min(127, n[j] + 1) if need > 0 else max(-127, n[j] - 1)
                v[:, :, i, o] = n.reshape(v.shape[:2])
        return v

    @staticmethod
    def slopes8(alpha):
        """One PReLU layer's slopes in 8 bits: an encoding holding 0 and every slope, value = (byte + offset) * scale."""
        lo, hi = min(0.0, float(alpha.min())), max(0.0, float(alpha.max()))
        s = max((hi - lo) / 255, 1e-12)
        o = -int(np.round(-lo / s))
        b = np.clip(np.round(alpha.astype(np.float64) / s) - o, 0, 255).astype(np.int32)
        return s, o, b

    @classmethod
    def from_float(cls, nodes, final, quant, keep_sums=False):
        """keep_sums (write --keep-sums): each kernel's tap sum (an output channel's taps from one input channel) re-rounded to within
        half a step of its float sum, never in a channel kept on a training grid (keep_sums_v)."""
        q = cls()
        for n in nodes:
            if n["name"] == final:
                q.enc[final] = (1 / 255, 0)               # the answer is the brightness itself, 0..1 in 255 steps
            else:
                lo, hi = quant.lo[n["name"]], quant.hi[n["name"]]
                s = max((hi - lo) / 255, 1e-12)
                q.enc[n["name"]] = (s, -int(np.round(-lo / s)))
                if n.get("relu"):                         # the ReLU is the encoding's floor: it holds only if that range starts at 0
                    assert q.enc[n["name"]][1] == 0, (n["name"], lo)
        for n in nodes:
            if n["kind"] == "prelu":
                s, o, b = cls.slopes8(n["alpha"])
                q.alpha8[n["name"]] = (s, o, b)
                q.alpha[n["name"]] = ((b + o) * s).astype(np.float32)
            if n["kind"] != "conv":
                continue
            w = n["w"]
            ws = np.abs(w).reshape(-1, w.shape[-1]).max(axis=0) / 127
            ws = np.where(ws > 0, ws, 1.0).astype(np.float32)
            v = np.clip(np.round(w / ws), -127, 127).astype(np.int32)
            kept = np.zeros(w.shape[-1], bool)
            if "grid" in n:                               # --grid: the training grid's integers and scale where they fit
                gws, gv, kept = cls.on_grid(w, n["grid"], n["name"])
                ws = np.where(kept, gws, ws).astype(np.float32)
                v = np.where(kept, gv, v).astype(np.int32)
                q.grid[n["name"]] = [int(kept.sum()), int(np.isfinite(n["grid"]).sum())]
            if keep_sums:
                v = cls.keep_sums_v(w, ws, v, ~kept)
            q.v[n["name"]] = v
            q.ws[n["name"]] = ws
            b = np.round(n["b"].astype(np.float64) / (q.enc[n["src"]][0] * ws.astype(np.float64))).astype(np.int64)
            assert np.abs(b).max() < 2 ** 31, n["name"]
            q.bias[n["name"]] = b
            q.k[n["name"]], q.cin[n["name"]] = n["k"], w.shape[2]
        return q

    @classmethod
    def read(cls, quant_txt, plan_txt):
        """From a quant.txt and the plan it belongs to (any plan mode network: artcnn_npu.py's too)."""
        q, val, chans = cls(), {}, {IN: 4}
        for line in quant_txt.read_text(encoding="ascii").splitlines():
            p = line.split()
            if not p or p[0].startswith("#"):
                continue
            if p[0] == "act":
                q.enc[p[1]] = (float(p[2]), int(p[3]))
            elif p[0] == "w":
                q.ws[p[1]] = np.array(p[2:], np.float32)
            elif p[0] == "v":
                val[p[1]] = np.array(p[2:], np.int32)
            elif p[0] == "b":
                q.bias[p[1]] = np.array(p[2:], np.int64)
            elif p[0] == "a":                             # an older sim-only folder: float slopes
                q.alpha[p[1]] = np.array(p[2:], np.float32)
            elif p[0] == "alpha":
                s, o, b = float(p[2]), int(p[3]), np.array(p[4:], np.int32)
                q.alpha8[p[1]] = (s, o, b)
                q.alpha[p[1]] = ((b + o) * s).astype(np.float32)
        nodes = parse_plan(plan_txt)
        for n in nodes:
            if n["kind"] == "conv":
                q.k[n["name"]], q.cin[n["name"]] = n["k"], chans[n["src"]]
                q.v[n["name"]] = val[n["name"]].reshape(n["k"], n["k"], chans[n["src"]], n["cout"])
                chans[n["name"]] = n["cout"]
            else:
                chans[n["name"]] = chans[inputs_of(n)[0]]
        return q, nodes

    def text(self, stem, nodes, final):
        lines = [f"# {stem} in 8 bits for an NPU model runner's plan mode, from cnn_npu.py write"]
        lines += [f"act {n} {s!r} {o}" for n, (s, o) in self.enc.items()]
        for n in nodes:
            if n["kind"] == "conv":
                m = n["name"]
                lines += [f"w {m} " + " ".join(repr(float(x)) for x in self.ws[m]), f"v {m} " + " ".join(map(str, self.v[m].ravel())),
                          f"b {m} " + " ".join(map(str, self.bias[m]))]
            elif n["kind"] == "prelu":                    # alpha <prelu> <scale> <offset> <one byte a channel>
                s, o, b = self.alpha8[n["name"]]
                lines.append(f"alpha {n['name']} {s!r} {o} " + " ".join(map(str, b)))
        return "\n".join(lines) + "\n"

    def real(self, name, q):
        s, o = self.enc[name]
        return (q.astype(np.float32) + o) * np.float32(s)

    def weights(self, m):
        """A convolution's 8-bit weights as real numbers [k, k, cin, cout]."""
        return (self.v[m] * self.ws[m]).astype(np.float32)

    def acc(self, n, t):
        """One node in numpy on 8-bit inputs t, as a real number before its output encoding."""
        if n["kind"] == "add":
            return self.real(n["a"], t[n["a"]]) + self.real(n["b"], t[n["b"]])
        if n["kind"] == "prelu":
            x = self.real(n["src"], t[n["src"]])
            return np.where(x >= 0, x, self.alpha[n["name"]] * x)
        m, si = n["name"], self.enc[n["src"]][0]
        b = (self.bias[m] * si * self.ws[m].astype(np.float64)).astype(np.float32)
        return conv(self.real(n["src"], t[n["src"]]), self.weights(m), b)

    def requant(self, name, y):
        s, o = self.enc[name]
        return np.clip(np.round(y / np.float32(s)) - o, 0, 255).astype(np.uint8)

    def step(self, n, t):
        """One node in numpy on 8-bit inputs t, to 8 bits (the HTP rounds differently: within one level)."""
        return self.requant(n["name"], self.acc(n, t))


def parse_plan(path):
    nodes = []
    for line in path.read_text(encoding="ascii").splitlines():
        p = line.split()
        if not p or p[0].startswith("#") or p[0] == "out":
            continue
        if p[0] == "conv":
            if p[4] != "1":
                raise SystemExit(f"{path}: stride {p[4]}: not read here")
            nodes.append(dict(kind="conv", name=p[1], src=p[2], k=int(p[3]), cout=int(p[5])))
        elif p[0] == "add":
            nodes.append(dict(kind="add", name=p[1], a=p[2], b=p[3]))
        elif p[0] == "prelu":
            nodes.append(dict(kind="prelu", name=p[1], src=p[2]))
        else:
            raise SystemExit(f"{path}: op {p[0]}: not read here")
    return nodes


# ---- pictures and scores -------------------------------------------------------------------------------------------------------

def up(ans):
    """[H, W, 4] (8-bit or float 0..1) -> the doubled brightness [2H, 2W], depth to space (channel = row * 2 + column)."""
    x = ans.astype(np.float32) / 255 if ans.dtype == np.uint8 else ans
    h, w, _ = x.shape
    out = np.empty((2 * h, 2 * w), np.float32)
    for i in range(4):
        out[i // 2::2, i % 2::2] = x[..., i]
    return out


def psnr(a, b):
    return round(float(10 * np.log10(1 / max(float(np.mean((a - b) ** 2)), 1e-12))), 3)


def gray(a, path):
    Image.fromarray(np.round(np.clip(a, 0, 1) * 255).astype(np.uint8)).save(path)


# ---- write ---------------------------------------------------------------------------------------------------------------------

def frame_names(spec, layers):
    scenes, first, last, step = spec.split(":")
    names = [f"{sc}_{t:02d}" for sc in scenes for t in range(int(first), int(last) + 1, int(step))]
    return names + ([layers] if layers not in names else [])


def mask(nodes, in_mod=8, in_lane=7, out_from=16):
    """The network with the faulty products' weights set to zero and nothing else changed: in every convolution wider than 16
    channels, the weight from an input channel in_lane mod in_mod to an output channel whose offset in its chunk of 32 is out_from
    or more (Round B: the products that fail). The layout stays as it is (32 channels stay one chunk); the answer changes, since the
    network was not trained so (the stem gets _mask)."""
    out = []
    for n in nodes:
        n = dict(n)
        if n["kind"] == "conv" and n["cout"] > 16:
            w = n["w"].copy()
            ins = [c for c in range(w.shape[2]) if c % in_mod == in_lane]
            outs = [o for o in range(w.shape[3]) if o % 32 >= out_from]
            w[np.ix_(range(w.shape[0]), range(w.shape[1]), ins, outs)] = 0
            n["w"] = w
        out.append(n)
    return out


def attach_grid(nodes, grid_json):
    """--grid: each listed convolution (keyed by its op index in the .cnn, so node c<index + 1>) gets its scales as n['grid']."""
    convs = json.loads(Path(grid_json).read_text(encoding="utf-8"))["convs"]
    by_name = {n["name"]: n for n in nodes if n["kind"] == "conv"}
    for key, scales in convs.items():
        n = by_name.get(f"c{int(key) + 1}")
        if n is None or len(scales) != n["cout"]:
            raise SystemExit(f"{grid_json}: op {key} is not a convolution of {len(scales)} channels in this network")
        n["grid"] = np.array(scales, np.float64)


def calibrate(nodes, final, pictures, pct, say=None):
    """Every activation's range but the answer's, from the float network on the pictures (brightness, 0..1, already rounded to 8
    bits): each picture's percentile, the widest over the pictures, holding 0 (sim.Quant); a guarded tensor's on its real channels
    alone; a Hardtanh(0, 1) result exactly 0..1. say(i): called after picture i."""
    quant = sim.Quant(8, pct)

    def observe(n, t_):
        v = float_step(n, t_)
        if n["name"] != final:
            quant.observe(n["name"], v[..., n["real"]] if "real" in n else v)
        return v
    for i, y in enumerate(pictures):
        run(nodes, np.dstack([y] + [np.zeros_like(y)] * 3).astype(np.float32), observe)
        if say:
            say(i)
    for n in nodes:                                      # Hardtanh(0, 1): exactly 0..1 in 255 steps, never a percentile
        if n.get("clip") and n["name"] != final:
            quant.lo[n["name"]], quant.hi[n["name"]] = 0.0, 1.0
    return quant


def write(a):
    nodes, final = network(a.cnn)
    stem = a.cnn.stem
    if a.grid:
        attach_grid(nodes, a.grid)
    if a.guard:
        nodes = guard(nodes, {int(v) for v in a.guard.split(",")})
        stem += "_guard"
    if a.mask:
        nodes = mask(nodes)
        stem += "_mask"
    items = [item.split(":") for item in a.calib.split(",")]
    pictures = [np.round(brightness(a.dump / f"{sc}_{int(t):02d}_in.ppm") * 255) / 255 for sc, t in items]
    quant = calibrate(nodes, final, pictures, a.pct, say=lambda i: print(f"calibrated on {items[i][0]}_{int(items[i][1]):02d}", flush=True))
    q = Q8.from_float(nodes, final, quant, keep_sums=a.keep_sums)
    dev = a.out / "device"
    nd, pc = dev / stem, a.out / stem
    for d in (dev / "in", nd, pc / "want"):
        d.mkdir(parents=True, exist_ok=True)
    lines = plan_lines(nodes)
    (nd / "quant.txt").write_text(q.text(stem, nodes, final), encoding="ascii", newline="\n")
    (nd / "plan.txt").write_text("\n".join(lines + [f"out {final}"]) + "\n", encoding="ascii", newline="\n")
    back = nodes[:a.read_back] + [nodes[-1]] if 0 < a.read_back < len(nodes) else nodes   # a deep wide network: the first layers only
    (nd / "plan_all.txt").write_text("\n".join(lines + [f"out {n['name']}" for n in back]) + "\n", encoding="ascii", newline="\n")
    frames = frame_names(a.frames, a.layers)
    old = dev / "frames.txt"
    if old.exists() and old.read_text(encoding="ascii").split() != frames:
        raise SystemExit(f"{old} lists other frames: one round folder, one set of frames")
    old.write_text("\n".join(frames) + "\n", encoding="ascii", newline="\n")
    scores, size = {}, None
    for f in frames:
        y = brightness(a.dump / f"{f}_in.ppm")
        y8 = np.round(y * 255).astype(np.uint8)
        x8 = four(y8)
        (dev / "in" / f).mkdir(exist_ok=True)
        p = dev / "in" / f / "in8.raw"
        if p.exists() and p.read_bytes() != x8.tobytes():
            raise SystemExit(f"{p} differs from this dump's frame: one round folder, one dump")
        x8.tofile(p)
        want = run(nodes, x8, q.step)[final]
        want.tofile(pc / "want" / f"{f}.raw")
        fl = run(nodes, np.dstack([y8.astype(np.float32) / 255] + [np.zeros(y.shape, np.float32)] * 3), float_step)[final]
        truth = brightness(a.dump / f"{f}_truth.ppm")
        if truth.shape == up(want).shape:
            scores[f] = {"int8": psnr(up(want), truth), "float": psnr(up(np.clip(fl, 0, 1)), truth)}
        else:                                             # (a 720p dump's truth is 1080p, not the doubled 1440p: 8 bits against float)
            scores[f] = {"int8_vs_float": psnr(up(want), up(np.clip(fl, 0, 1)))}
        size = y.shape
        print(f, scores[f], flush=True)
    meta = {"stem": stem, "cnn": a.cnn.name, "h": size[0], "w": size[1], "final": final,
            "frames": frames, "layers": a.layers,
            "reruns": a.reruns, "pct": a.pct, "calib": a.calib,
            "nodes": [{k: v for k, v in n.items() if k not in ("w", "b", "alpha", "grid", "real")} for n in nodes],
            "widest": max(n.get("cout", 0) for n in nodes), "psnr": scores,
            **({"grid": {"file": a.grid.name, "kept": q.grid}} if a.grid else {}), **({"keep_sums": True} if a.keep_sums else {}),
            "ranges": {n: [round(s * o, 4), round(s * (255 + o), 4)] for n, (s, o) in q.enc.items()}}
    (pc / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps({"stem": stem, "frames": len(frames), "size": list(size), "widest": meta["widest"], **({"grid": q.grid} if a.grid else {}),
                      **{f"{k}_mean_psnr": round(float(np.mean([s[k] for s in scores.values()])), 3) for k in next(iter(scores.values()))}}))


def proof(a):
    """The PReLU proof beside a written network: device/<stem>_prelu/ (quant.txt, plan.txt, plan_all.txt), device/in/ramp/in8.raw
    and <stem>_prelu/meta.json (proof: true). --extra quant.txt files of the same network (its 720p numbers, say) add their PReLU
    layers too, so one round proves every encoding the upscaler will use."""
    dev, stem = a.out / "device", a.stem
    meta = json.loads((a.out / stem / "meta.json").read_text(encoding="utf-8"))
    h, w = meta["h"], meta["w"]
    sources = [("", dev / stem / "quant.txt")] + [(f"x{i}", Path(p)) for i, p in enumerate(a.extra)]
    pq, nodes = Q8(), []
    for tag, path in sources:
        q, net = Q8.read(path, dev / stem / "plan_all.txt")
        for n in net:
            if n["kind"] != "prelu":
                continue
            src, p = n["src"], n["name"]
            k, r = f"k{tag}{p}", f"q{tag}{p}"
            s, o = q.enc[src]
            c = int(q.alpha8[p][2].size)
            v = np.zeros((1, 1, 4, c), np.int32)
            v[0, 0, 0, :] = 127                            # every channel copies the brightness byte ...
            pq.v[k], pq.ws[k] = v, np.full(c, s * 255 / 127, np.float32)
            pq.bias[k] = np.full(c, 127 * o, np.int64)     # ... into this layer's input encoding: byte q -> byte q, (q + o) * s
            pq.k[k], pq.cin[k], pq.enc[k] = 1, 4, (s, o)
            pq.enc[r], pq.alpha8[r] = q.enc[p], q.alpha8[p]
            pq.alpha[r] = q.alpha[p]
            nodes += [dict(kind="conv", name=k, src=IN, k=1, cout=c), dict(kind="prelu", name=r, src=k)]
    if not nodes:
        raise SystemExit(f"{stem} has no PReLU: nothing to prove")
    ps = f"{stem}_prelu"
    nd, pc = dev / ps, a.out / ps
    nd.mkdir(parents=True, exist_ok=True)
    pc.mkdir(parents=True, exist_ok=True)
    lines, final = plan_lines(nodes), nodes[-1]["name"]
    (nd / "quant.txt").write_text(pq.text(ps, nodes, final).replace("from cnn_npu.py write", "from cnn_npu.py proof"),
                                  encoding="ascii", newline="\n")
    # plan.txt (the reruns and the time) reads back every PReLU's result, so that no branch is left without a reader
    (nd / "plan.txt").write_text("\n".join(lines + [f"out {n['name']}" for n in nodes if n["kind"] == "prelu"]) + "\n",
                                 encoding="ascii", newline="\n")
    (nd / "plan_all.txt").write_text("\n".join(lines + [f"out {n['name']}" for n in nodes]) + "\n", encoding="ascii", newline="\n")
    (nd / "noframes").write_text("the round's pictures are not run through a proof (the lab's on-device round)\n", encoding="ascii", newline="\n")
    yy, xx = np.mgrid[0:h, 0:w]
    ramp = four(((xx + 7 * yy) % 256).astype(np.uint8))   # every byte about h * w / 256 times, at every column and row mod 8
    (dev / "in" / "ramp").mkdir(parents=True, exist_ok=True)
    ramp.tofile(dev / "in" / "ramp" / "in8.raw")
    # numpy's answer for the check of itself: the copies must give back the ramp byte for byte
    t = run(nodes, ramp, pq.step, keep=True)
    for n in nodes:
        if n["kind"] == "conv":
            assert np.array_equal(t[n["name"]], np.repeat(ramp[..., :1], n["cout"], axis=2)), n["name"]
    pm = {"stem": ps, "proof": True, "of": stem, "extra": [str(p) for _, p in sources[1:]], "h": h, "w": w, "final": final,
          "layers": "ramp", "reruns": 3, "widest": max(n.get("cout", 0) for n in nodes), "frames": [],
          "outs": [n["name"] for n in nodes if n["kind"] == "prelu"],
          "prelu": {n["name"]: {"in": pq.enc[n["src"]], "out": pq.enc[n["name"]], "slopes": [round(float(x), 5) for x in pq.alpha[n["name"]]]}
                    for n in nodes if n["kind"] == "prelu"}}
    (pc / "meta.json").write_text(json.dumps(pm, indent=1), encoding="utf-8")
    print(json.dumps({"stem": ps, "layers": len(nodes) // 2, "size": [h, w], "final": final}))
    return 0


def judge_proof(a, meta, rep):
    """A proof stem: every tensor of the ramp frame within one level of numpy on the NPU's own input, and its reruns identical."""
    h, w, final = meta["h"], meta["w"], meta["final"]
    dev, res = a.out / "device", a.pulled / a.stem
    q, nodes = Q8.read(dev / a.stem / "quant.txt", dev / a.stem / "plan_all.txt")
    in8 = np.fromfile(dev / "in" / "ramp" / "in8.raw", np.uint8).reshape(h, w, 4)
    c = channels(nodes)[final]
    if (res / "one" / f"{final}_native.raw").exists():
        rep["layers"], _ = check_layers(q, nodes, in8, lambda n, ch: np.fromfile(res / "one" / f"{n}_native.raw", np.uint8).reshape(h, w, ch))
    else:
        rep["layers"] = "missing"
    rep["reruns"], same = {}, True
    for name in meta.get("outs", [final]):              # every PReLU result of the plan, run after run: the same bytes each time
        runs = sorted(res.glob(f"rerun/{name}_native_*.raw"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))
        st = [np.fromfile(p, np.uint8).reshape(h, w, c) for p in runs]
        r = {"runs": len(st), "identical_to_first": int(sum(np.array_equal(st[0], s) for s in st[1:]))}
        rep["reruns"][name] = r
        same = same and r["runs"] > 1 and r["identical_to_first"] == r["runs"] - 1
    ok = isinstance(rep["layers"], dict) and rep["layers"]["largest_any_layer"] <= 1 and same
    rep["passed"] = bool(ok)
    (a.out / a.stem / "judge.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    short = {"stem": a.stem, "passed": rep["passed"], "reruns_all_identical": same,
             "reruns": {k: v["runs"] for k, v in rep["reruns"].items()}}
    if isinstance(rep["layers"], dict):
        short["layers"] = {k: (v["largest"], v["pct_off_by_1"]) for k, v in rep["layers"].items() if isinstance(v, dict)}
    print(json.dumps(short))
    return 0 if ok else 2


# ---- judge ---------------------------------------------------------------------------------------------------------------------

def check_layers(q, nodes, in8, tensor):
    """Each node in numpy on the NPU's own inputs (tensor(name, channels) reads one back) against the NPU's output.
    A PReLU right after a convolution is checked as the HTP computes it: on that convolution's result before its 8-bit rounding
    (the convolution's own inputs read back), not on the 8-bit tensor read back (2026-12-06, FSRCNNX 16-0-4-1 on the Thor: within one
    level that way in every such layer, up to 32 levels off on the read-back tensor). 'on_8bit_input' keeps that second comparison."""
    chans, report, faults = channels(nodes), {}, {}
    by = {n["name"]: n for n in nodes}
    worst = 0
    for n in nodes:
        src = by.get(n["src"]) if n["kind"] == "prelu" else None
        after_conv = src is not None and src["kind"] == "conv"
        try:
            t = {s: (in8 if s == IN else tensor(s, chans[s])) for s in inputs_of(n)}
            got = tensor(n["name"], chans[n["name"]]).astype(np.int16)
            ts = {s: (in8 if s == IN else tensor(s, chans[s])) for s in inputs_of(src)} if after_conv else None
        except FileNotFoundError:                          # plan_all.txt read back only some tensors (write --read-back)
            report[n["name"]] = "not read back"
            continue
        plain = q.step(n, t).astype(np.int16)
        if after_conv:
            x = q.acc(src, ts)
            want = q.requant(n["name"], np.where(x >= 0, x, q.alpha[n["name"]] * x)).astype(np.int16)
        else:
            want = plain
        d = got - want
        bad = np.abs(d) > 1
        ys, xs, cs = np.nonzero(bad)
        wv, gv = want[bad], got[bad]
        rule = np.zeros(wv.shape, bool)
        for dw in (-1, 0, 1):                              # a right value within one level (rounding) whose bits 5 and 6 differ
            w = np.clip(wv + dw, 0, 255)
            rule |= (((w & 0x60) == 0x20) | ((w & 0x60) == 0x40)) & (gv == (w & 0x9F))
        lanes = Counter(zip(cs.tolist(), (xs % 8).tolist(), (ys % 8).tolist()))
        susc = {}
        for (lc, lx, ly) in lanes:
            sub = want[ly::8, lx::8, lc]
            susc[f"{lc},{lx},{ly}"] = int(np.sum(((sub & 0x60) == 0x20) | ((sub & 0x60) == 0x40)))
        worst = max(worst, int(np.abs(d).max()))
        report[n["name"]] = {
            "op": f"{n['kind']} {chans[n['name']]} channels", "largest": int(np.abs(d).max()),
            "pct_off_by_1": round(float(100 * (np.abs(d) == 1).mean()), 3), "faults": int(bad.sum()),
            "bit_rule": int(rule.sum()), "up": int((d[bad] > 0).sum()),
            "differences": {str(k): v for k, v in Counter(d[bad].tolist()).most_common(6)},
            "lanes": {f"{lc},{lx},{ly}": v for (lc, lx, ly), v in sorted(lanes.items())},
            "crouton_offsets": sorted({ly * 256 + lx * 32 + lc % 32 for (lc, lx, ly) in lanes}),
            "susceptible_in_lane": susc,
            "zero_share": round(float((want == 0).mean()), 3),
            # where the faults sit: pixel (column mod 8, row mod 8) and channel offset in its chunk of 32
            "pixel_lanes": {f"{px},{py}": v for (px, py), v in Counter(zip((xs % 8).tolist(), (ys % 8).tolist())).most_common(6)},
            "channel_offsets": {str(k): v for k, v in sorted(Counter((cs % 32).tolist()).items())},
            "faulty_pixels": int(len(set(zip(ys.tolist(), xs.tolist())))),
        }
        if after_conv:
            p = np.abs(got - plain)
            report[n["name"]]["on_8bit_input"] = {"largest": int(p.max()), "pct_over_1": round(float(100 * (p > 1).mean()), 3)}
        faults[n["name"]] = (ys, xs, cs)
    report["largest_any_layer"] = worst
    return report, faults


def check(a):
    q, nodes = Q8.read(a.dev / "quant.txt", a.dev / "plan_all.txt")
    in8 = np.fromfile(a.in8, np.uint8).reshape(a.h, a.w, 4)
    report, _ = check_layers(q, nodes, in8, lambda n, c: np.fromfile(a.tensors / f"{n}_native.raw", np.uint8).reshape(a.h, a.w, c))
    print(json.dumps(report))
    return 0 if report["largest_any_layer"] <= 1 else 2


def diff_stats(got, want):
    d = np.abs(got.astype(np.int16) - want.astype(np.int16))
    return {"largest": int(d.max()), "mean": round(float(d.mean()), 4),
            **{f"pct_over_{k}": round(float(100 * (d > k).mean()), 4) for k in (0, 1, 2, 4, 8, 16)}}


def rerun_report(st, want, pics, tag):
    """st [runs, H, W, 4]: the answers of one frame, run after run; want: numpy's 8-bit answer without faults. The rounding is the
    same every run, so what changes is the fault: how many values move and how far, where the moved pixels sit (column and row mod 8
    at the network's input size), and pictures: the spread (x16), the worst place (the runs lowest and highest there, then numpy,
    at 4x, 48 x 48 input pixels), one run and numpy."""
    h, w = st.shape[1:3]
    spread = st.max(axis=0).astype(np.int16) - st.min(axis=0)
    r = {"runs": len(st), "largest_spread": int(spread.max()),
         **{f"pct_values_spread_over_{k}": round(float(100 * (spread > k).mean()), 5) for k in (0, 1, 2, 4, 8, 16)},
         "values_changed": int((spread > 0).sum()),
         "identical_to_first": int(sum(np.array_equal(st[0], s) for s in st[1:])),
         "vs_numpy_each_run": {k: [diff_stats(s, want)[k] for s in st] for k in ("largest", "pct_over_1", "pct_over_4")}}
    pair = [int(np.count_nonzero(st[i] != st[i + 1])) for i in range(len(st) - 1)]
    r["values_differing_between_consecutive_runs"] = {"min": min(pair), "median": int(np.median(pair)), "max": max(pair)} if pair else None
    big = spread.max(axis=2)
    yy, xx = np.nonzero(big > 1)                            # input-size pixels whose answer moved by more than a level
    r["moved_pixels_by_col_row_mod8"] = {f"{cx},{cy}": v for (cx, cy), v in Counter(zip((xx % 8).tolist(), (yy % 8).tolist())).most_common(8)}
    for k in (1, 4, 8, 16):
        r[f"moved_pixels_over_{k}"] = int((big > k).sum())
    gray(up(np.minimum(spread * 16, 255).astype(np.uint8)), pics / f"{tag}_spread_x16.png")
    if spread.max() > 0:
        cy, cx, _ = np.unravel_index(int(np.argmax(spread)), spread.shape)
        y0, x0 = int(np.clip(cy - 24, 0, h - 48)), int(np.clip(cx - 24, 0, w - 48))
        lo, hi = int(np.argmin(st[:, cy, cx, :].min(axis=1))), int(np.argmax(st[:, cy, cx, :].max(axis=1)))
        tiles = [up(st[i])[2 * y0:2 * y0 + 96, 2 * x0:2 * x0 + 96] for i in (lo, hi)] + [up(want)[2 * y0:2 * y0 + 96, 2 * x0:2 * x0 + 96]]
        gray(np.concatenate([np.kron(t, np.ones((4, 4), np.float32)) for t in tiles], axis=1),
             pics / f"{tag}_worst_runs_{lo}_{hi}_numpy_at_{cx}x{cy}.png")
        r["worst_place"] = {"x": int(cx), "y": int(cy), "runs_low_high": [lo, hi]}
    gray(up(st[0]), pics / f"{tag}_run0.png")
    gray(up(want), pics / f"{tag}_numpy.png")
    return r


def mac_lane_x(n, from_input, cout):
    """Round A (2026-12-06, one-hot graphs, unsigned weights): the column mod 8 of the faulty output pixels: 6 for outputs wider
    than 32 channels, else 6 minus the kernel's half width (6 minus twice that for a layer reading the graph's input). The row mod 8
    is always 6. Round B (signed per-channel weights, ArtCNN) put every 3x3 layer, 64 channels wide too, at column 5: a model with
    "col" uses that column instead."""
    side = (n["k"] - 1) // 2
    return 6 if cout > 32 else 6 - (2 * side if from_input else side)


def mac_fault_step(q, nodes, model, rng, counts):
    """q.step with the fault as Round A measured it (model "kind": "mac"): in a convolution, the product of an input channel
    whose index is in_lane mod in_mod (7 mod 8) and an output channel whose offset in its chunk of 32 is out_from or more (16-31)
    goes wrong at the output pixels of row 6 and column mac_lane_x (mod 8): the input byte, if bits 5 and 6 differ, enters it
    with both replaced by their AND, in a share p of the cases. "shared": one draw per pixel, tap and input channel, felt by every
    such output channel (true), or one per output channel too (false). "col": the column mod 8 (Round B: 5) instead of
    mac_lane_x's; "p_layer": {name: p} for a layer measured at its own rate. counts[name] gets the corrupted products a run."""
    def step(n, t):
        if n["kind"] != "conv":
            return q.step(n, t)
        m = n["name"]
        y = q.acc(n, t)
        h, w, cout = y.shape
        cin = q.cin[m]
        outs = np.array([o for o in range(cout) if o % 32 >= model["out_from"]], int)
        ins = np.array([p for p in range(cin) if p % model["in_mod"] == model["in_lane"]], int)
        if outs.size == 0 or ins.size == 0:
            return q.requant(m, y)
        k, side = n["k"], (n["k"] - 1) // 2
        x0 = model["col"] if "col" in model else mac_lane_x(n, n["src"] == IN, cout)
        p_fail = model.get("p_layer", {}).get(m, model["p"])      # a layer's own rate where one was measured (explain)
        rows, cols = np.arange(6, h, 8), np.arange(x0, w, 8)
        xin = t[n["src"]]
        s_in = q.enc[n["src"]][0]
        wt = q.weights(m)
        delta = np.zeros((rows.size, cols.size, outs.size), np.float32)
        hits = 0
        for ky in range(k):
            for kx in range(k):
                r, c = rows + ky - side, cols + kx - side
                rv, cv = (r >= 0) & (r < h), (c >= 0) & (c < w)          # the zero padding is not an input byte: left alone
                xb = xin[np.ix_(np.clip(r, 0, h - 1), np.clip(c, 0, w - 1), ins)].astype(np.int16)
                ok = (rv[:, None] & cv[None, :])[..., None]
                susc = (((xb & 0x60) == 0x20) | ((xb & 0x60) == 0x40)) & ok
                if model.get("shared", True):
                    hit = susc & (rng.random(xb.shape) < p_fail)
                    dx = ((xb & 0x9F) - xb) * hit * np.float32(s_in)
                    delta += dx.astype(np.float32) @ wt[ky, kx][np.ix_(ins, outs)]
                    hits += int(hit.sum())
                else:
                    for j, o in enumerate(outs):
                        hit = susc & (rng.random(xb.shape) < p_fail)
                        delta[..., j] += (((xb & 0x9F) - xb) * hit * np.float32(s_in)).astype(np.float32) @ wt[ky, kx][ins, o]
                        hits += int(hit.sum())
        y[np.ix_(rows, cols, outs)] += delta
        counts[m] = counts.get(m, 0) + hits
        return q.requant(m, y)
    return step


def fault_step(q, nodes, model, rng, counts):
    """q.step with the fault as model describes it ("kind": "mac" goes to mac_fault_step, Round A's measured form; otherwise
    the form documented before 2026-12-06, a wrong output byte): {"p": share of susceptible bytes that fail each run, "lanes": {"default":
    [[channel mod 32, column mod 8, row mod 8], ...], "<n>": [...] for the n-th convolution (1-based) if it differs}, "add": whether
    sums fail too}. A susceptible byte (bits 5 and 6 different) in a lane fails with bits 5 and 6 replaced by their AND; a lane's
    channel repeats in every chunk of 32 channels the tensor has; "add": whether element-wise nodes (sums, PReLU) fail too.
    counts[name] gets the bytes changed."""
    if model.get("kind") == "mac":
        return mac_fault_step(q, nodes, model, rng, counts)
    index = {n["name"]: i + 1 for i, n in enumerate(m for m in nodes if m["kind"] == "conv")}

    def step(n, t):
        y = q.step(n, t)
        if n["kind"] != "conv" and not model.get("add"):
            return y
        lanes = model["lanes"].get(str(index.get(n["name"], 0)), model["lanes"]["default"])
        c_all = y.shape[2]
        hit = 0
        for c0 in range(0, c_all, 32):
            for lc, lx, ly in lanes:
                if c0 + lc >= c_all:
                    continue
                sub = y[ly::8, lx::8, c0 + lc]
                m = (((sub & 0x60) == 0x20) | ((sub & 0x60) == 0x40)) & (rng.random(sub.shape) < model["p"])
                sub[m] &= np.uint8(0x9F)
                y[ly::8, lx::8, c0 + lc] = sub
                hit += int(m.sum())
        counts[n["name"]] = counts.get(n["name"], 0) + hit
        return y
    return step


def inject(a):
    """The fault model on numpy's 8-bit network, --runs times on the layers frame: rerun_report as judge makes it from the NPU."""
    pc = a.out / a.stem
    meta = json.loads((pc / "meta.json").read_text(encoding="utf-8"))
    h, w, final, lay = meta["h"], meta["w"], meta["final"], meta["layers"]
    model = json.loads(a.model.read_text(encoding="utf-8"))
    q, nodes = Q8.read(a.out / "device" / a.stem / "quant.txt", a.out / "device" / a.stem / "plan_all.txt")
    x = np.fromfile(a.out / "device" / "in" / lay / "in8.raw", np.uint8).reshape(h, w, 4)
    want = np.fromfile(pc / "want" / f"{lay}.raw", np.uint8).reshape(h, w, 4)
    rng, counts, st = np.random.default_rng(a.seed), {}, []
    for i in range(a.runs):
        st.append(run(nodes, x, fault_step(q, nodes, model, rng, counts))[final])
        print(f"run {i}", flush=True)
    pics = pc / "pictures"
    pics.mkdir(exist_ok=True)
    rep = {"stem": a.stem, "model": model, "rerun": rerun_report(np.stack(st), want, pics, f"{lay}_{a.name}"),
           "bytes_changed_per_run": {k: round(v / a.runs, 1) for k, v in counts.items()}}   # (input bytes hit, not output bytes)
    (pc / f"{a.name}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep["rerun"].items() if k != "vs_numpy_each_run"}))
    print(json.dumps(rep["bytes_changed_per_run"]))
    return 0


def judge(a):
    pc = a.out / a.stem
    meta = json.loads((pc / "meta.json").read_text(encoding="utf-8"))
    h, w, final, lay = meta["h"], meta["w"], meta["final"], meta["layers"]
    dev = a.out / "device"
    res = a.pulled / a.stem
    pics = pc / "pictures"
    pics.mkdir(exist_ok=True)
    rep = {"stem": a.stem, "widest": meta["widest"]}
    tj = res / "time.json"
    if tj.exists():
        try:
            rep["time"] = json.loads(tj.read_text(encoding="utf-8", errors="replace").strip().splitlines()[0])
        except (ValueError, IndexError):
            rep["time"] = tj.read_text(encoding="utf-8", errors="replace")[-300:]
    if meta.get("proof"):
        return judge_proof(a, meta, rep)
    in8 = np.fromfile(dev / "in" / lay / "in8.raw", np.uint8).reshape(h, w, 4)
    want_lay = np.fromfile(pc / "want" / f"{lay}.raw", np.uint8).reshape(h, w, 4)
    # layers
    one = res / "one"
    q, nodes = Q8.read(dev / a.stem / "quant.txt", dev / a.stem / "plan_all.txt")
    if (one / f"{final}_native.raw").exists():
        rep["layers"], _ = check_layers(q, nodes, in8, lambda n, c: np.fromfile(one / f"{n}_native.raw", np.uint8).reshape(h, w, c))
        got = np.fromfile(one / f"{final}_native.raw", np.uint8).reshape(h, w, 4)
        rep["one_vs_numpy"] = diff_stats(got, want_lay)
    else:
        rep["layers"] = "missing"
    # rerun
    runs = sorted(res.glob(f"rerun/{final}_native_*.raw"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))
    if runs:
        st = np.stack([np.fromfile(p, np.uint8).reshape(h, w, 4) for p in runs])
        rep["rerun"] = rerun_report(st, want_lay, pics, f"{lay}_npu")
        # the same frame from other processes (one/ read every tensor back, frames/ the answer only): do they differ from a run of
        # the rerun graph as much as two runs of that one graph differ from each other?
        sep = {}
        for kind, p in (("one", one / f"{final}_native.raw"), ("frames", res / "frames" / lay / f"{final}_native.raw")):
            if p.exists():
                sep[f"{kind}_vs_rerun0_values_differing"] = int(np.count_nonzero(np.fromfile(p, np.uint8).reshape(h, w, 4) != st[0]))
        rep["separate_processes"] = sep
    else:
        rep["rerun"] = "missing"
    if (res / "bias.txt").exists():
        rep["bias"] = (res / "bias.txt").read_text(encoding="ascii").strip()
    # frames
    rows, d = [], {}
    for f in meta["frames"]:
        p = res / "frames" / f / f"{final}_native.raw"
        if not p.exists():
            continue
        got = np.fromfile(p, np.uint8).reshape(h, w, 4)
        want = np.fromfile(pc / "want" / f"{f}.raw", np.uint8).reshape(h, w, 4)
        s = diff_stats(got, want)
        row = {"frame": f, **{k: s[k] for k in ("largest", "pct_over_1", "pct_over_4", "pct_over_8")}, **meta["psnr"][f]}
        if a.dump:
            row["npu"] = psnr(up(got), brightness(a.dump / f"{f}_truth.ppm"))
        rows.append(row)
    if rows:
        d = {"frames": len(rows), "largest": max(r["largest"] for r in rows),
             "mean_pct_over_1": round(float(np.mean([r["pct_over_1"] for r in rows])), 4),
             "mean_pct_over_4": round(float(np.mean([r["pct_over_4"] for r in rows])), 4),
             "mean_psnr": {k: round(float(np.mean([r[k] for r in rows])), 3) for k in ("float", "int8", "npu") if k in rows[0]}}
    rep["frames"] = {"summary": d, "each": rows}
    (pc / "judge.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    short = {k: v for k, v in rep.items() if k not in ("layers", "frames")}
    short["layers_faults"] = {k: (v["faults"], v["bit_rule"], v["crouton_offsets"][:8]) for k, v in rep["layers"].items()
                              if isinstance(v, dict)} if isinstance(rep["layers"], dict) else rep["layers"]
    short["frames"] = d
    print(json.dumps(short))
    return 0


def exposed_delta(v):
    """What the bit rule does to bytes v (int array): bits 5 and 6 replaced by their AND, so 0, -32 (01) or -64 (10)."""
    b5, b6 = (v >> 5) & 1, (v >> 6) & 1
    return -(32 * b5 + 64 * b6) + 96 * (b5 & b6)


def explain_layer(q, n, x, got, model, draws, rng, control, min_eq):
    """One convolution: its NPU input x and output got (8 bits, read back). At the faulty lane (the pixel lane where check finds its
    faults), against the products of input channels in_lane mod in_mod (7 mod 8) and, as a control, channels control mod in_mod:
    - exposure: lane pixels with no exposed byte (bits 5 and 6 different) of those channels in their window, and with some, and the
      share of each group with an upper output more than 1.5 levels off (unclipped outputs only);
    - by_value: least squares, over all lane pixels, of the error on the summed weights of the window's bytes of those channels,
      split by bits 6 and 5 (00, 01, 10, 11): the mean change of such a byte, so the share that fails is -change/32 for 01 and
      -change/64 for 10, and 00 and 11 should not move;
    - greedy: per faulty pixel with at least min_eq unclipped upper outputs, add the candidate (tap, channel; the byte entering with
      the bit rule, felt by every upper output channel) that most lowers the squared error, until none does: the share of faulty
      pixels it reproduces within 1.5 levels, and the hits per exposed candidate;
    - simulated: the layer alone in numpy on the same input with mac_fault_step (draws times), against the NPU: faults (bytes more
      than 1 level off), the share of them up, per channel offset, and the rms error over the lane's upper outputs."""
    m = n["name"]
    s_in, (s_out, o_off) = q.enc[n["src"]][0], q.enc[m]
    want = q.step(n, {n["src"]: x}).astype(np.int16)
    want_u = q.acc(n, {n["src"]: x}).astype(np.float64) / s_out - o_off
    h, w, cout = got.shape
    cin, k = x.shape[2], n["k"]
    side = (k - 1) // 2
    d = got.astype(np.int16) - want
    bad = np.abs(d) > 1
    ys, xs, _ = np.nonzero(bad)
    if not ys.size:
        return {"faults": 0}
    (col, row), _ = Counter(zip((xs % 8).tolist(), (ys % 8).tolist())).most_common(1)[0]
    upper = np.array([o for o in range(cout) if o % 32 >= model["out_from"]])
    rows, cols = np.arange(row, h, 8), np.arange(col, w, 8)
    P = rows.size * cols.size
    xb = np.zeros((P, k, k, cin), np.int32)
    inside = np.zeros((P, k, k), bool)
    for ky in range(k):
        for kx in range(k):
            r, c = rows + ky - side, cols + kx - side
            ok = ((r >= 0) & (r < h))[:, None] & ((c >= 0) & (c < w))[None, :]
            xb[:, ky, kx] = x[np.ix_(np.clip(r, 0, h - 1), np.clip(c, 0, w - 1))].reshape(P, cin)
            inside[:, ky, kx] = ok.reshape(P)
    g = got[np.ix_(rows, cols)][..., upper].reshape(P, -1).astype(np.float64)
    wu = want_u[np.ix_(rows, cols)][..., upper].reshape(P, -1)
    use = (g > 0) & (g < 255) & (wu > 0.5) & (wu < 254.5)
    e = np.where(use, g - wu, 0.0)
    errmax = np.abs(e).max(axis=1)
    W = q.weights(m).astype(np.float64)[..., upper] * (s_in / s_out)          # output levels per input level
    rep = {"lane": [int(col), int(row)], "faults": int(bad.sum()), "up": int((d[bad] > 0).sum()),
           "faults_by_offset": {str(kk): v for kk, v in sorted(Counter((np.nonzero(bad)[2] % 32).tolist()).items())},
           "rms_upper_lane": round(float(np.sqrt(np.sum(e ** 2) / max(use.sum(), 1))), 3)}
    for tag, cls in (("rule_channels", model["in_lane"]), ("control_channels", control)):
        chs = [c for c in range(cin) if c % model["in_mod"] == cls]
        if not chs:
            continue
        dx = exposed_delta(xb[..., chs]) * inside[..., None]                    # [P, k, k, len(chs)]
        nexp = (dx != 0).sum(axis=(1, 2, 3))
        r = {"exposure": {lab: {"pixels": int(sel.sum()), "share_faulty": round(float((errmax[sel] > 1.5).mean()), 4) if sel.any() else None}
                          for lab, sel in (("none", nexp == 0), ("some", nexp > 0))}}
        bits = ((xb[..., chs] >> 5) & 3) * inside[..., None] + 4 * (~inside[..., None])  # 0..3, 4 outside the picture
        F = np.zeros((P, upper.size, 4))
        for b in range(4):
            F[..., b] = np.einsum("pyxc,yxco->po", (bits == b).astype(np.float64), W[:, :, chs, :])
        A, bb = F[use], e[use]
        live = np.abs(A).sum(axis=0) > 0
        coef = np.full(4, np.nan)
        coef[live] = np.linalg.lstsq(A[:, live], bb, rcond=None)[0]
        r["by_value_mean_change"] = {lab: None if np.isnan(coef[b]) else round(float(coef[b]), 2) for b, lab in enumerate(("00", "01", "10", "11"))}
        r["by_value_share_failing"] = {"01": None if np.isnan(coef[1]) else round(float(-coef[1] / 32), 3),
                                       "10": None if np.isnan(coef[2]) else round(float(-coef[2] / 64), 3)}
        V = dx[..., None].astype(np.float64) * W[:, :, chs, :][None]           # [P, k, k, len(chs), u]
        V = V.reshape(P, -1, upper.size)
        fitted = explained = hits = cand = 0
        for p in np.nonzero((errmax > 1.5) & (use.sum(axis=1) >= min_eq))[0]:
            mk = use[p]
            ep, vs = e[p, mk], V[p][:, mk]
            live_c = np.nonzero(np.abs(vs).sum(axis=1) > 0)[0]
            chosen, res = [], ep.copy()
            while True:
                best, bj = float(np.sum(res ** 2)) - 1.0, -1
                for j in live_c:
                    if j not in chosen:
                        s = float(np.sum((res - vs[j]) ** 2))
                        if s < best:
                            best, bj = s, j
                if bj < 0:
                    break
                chosen.append(bj)
                res = res - vs[bj]
            fitted += 1
            explained += int(np.abs(res).max() <= 1.5)
            hits += len(chosen)
            cand += live_c.size
        r["greedy"] = {"faulty_pixels_fitted": fitted, "reproduced_within_1.5": explained,
                       "share": round(explained / fitted, 4) if fitted else None, "hits_per_exposed": round(hits / max(cand, 1), 4)}
        rep[tag] = r
    if draws:
        mdl = dict(model, col=int(col))
        sims = []
        for _ in range(draws):
            y = mac_fault_step(q, [n], mdl, rng, {})(n, {n["src"]: x}).astype(np.int16)
            ds = y - want
            bs = np.abs(ds) > 1
            gs = y[np.ix_(rows, cols)][..., upper].reshape(P, -1).astype(np.float64)
            us = (gs > 0) & (gs < 255) & (wu > 0.5) & (wu < 254.5)
            sims.append((int(bs.sum()), int((ds[bs] > 0).sum()), Counter((np.nonzero(bs)[2] % 32).tolist()),
                         float(np.sqrt(np.sum(np.where(us, gs - wu, 0) ** 2) / max(us.sum(), 1)))))
        tot = Counter()
        for s in sims:
            tot.update(s[2])
        rep["simulated"] = {"model": mdl, "draws": draws, "faults": round(float(np.mean([s[0] for s in sims])), 1),
                            "up": round(float(np.mean([s[1] for s in sims])), 1),
                            "faults_by_offset": {str(kk): round(v / draws, 1) for kk, v in sorted(tot.items())},
                            "rms_upper_lane": round(float(np.mean([s[3] for s in sims])), 3)}
    return rep


def explain(a):
    """Every convolution read back in pulled/<stem>/one: explain_layer, into round/<stem>/explain.json."""
    pc = a.out / a.stem
    meta = json.loads((pc / "meta.json").read_text(encoding="utf-8"))
    h, w, lay = meta["h"], meta["w"], meta["layers"]
    model = json.loads(a.model.read_text(encoding="utf-8"))
    q, nodes = Q8.read(a.out / "device" / a.stem / "quant.txt", a.out / "device" / a.stem / "plan_all.txt")
    chans = channels(nodes)
    one = a.pulled / a.stem / "one"
    rng = np.random.default_rng(a.seed)
    rep = {"stem": a.stem, "rule": "bits 5 and 6 of an input byte replaced by their AND", "layers": {}}
    for n in nodes:
        if n["kind"] != "conv":
            continue
        src = n["src"]
        try:
            x = (np.fromfile(a.out / "device" / "in" / lay / "in8.raw", np.uint8).reshape(h, w, 4) if src == IN
                 else np.fromfile(one / f"{src}_native.raw", np.uint8).reshape(h, w, chans[src]))
            got = np.fromfile(one / f"{n['name']}_native.raw", np.uint8).reshape(h, w, chans[n["name"]])
        except FileNotFoundError:
            continue
        r = explain_layer(q, n, x, got, model, a.draws, rng, a.control, a.min_eq)
        r["input_offset"] = int(q.enc[src][1])
        rep["layers"][n["name"]] = r
        print(n["name"], json.dumps({kk: r.get(kk) for kk in ("lane", "faults", "up", "rms_upper_lane", "input_offset")}),
              json.dumps({t: {"greedy": r[t]["greedy"]["share"], "p": r[t]["by_value_share_failing"]} for t in ("rule_channels", "control_channels") if t in r}),
              json.dumps({kk: r["simulated"][kk] for kk in ("faults", "up", "rms_upper_lane")}) if "simulated" in r else "", flush=True)
    (pc / "explain.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("cnn", type=Path)
    w.add_argument("dump", type=Path)
    w.add_argument("out", type=Path)
    w.add_argument("--pct", type=float, default=99.99)
    w.add_argument("--calib", default="0:19,1:29,2:19,3:29")
    w.add_argument("--frames", default="0123:19:39:10")
    w.add_argument("--layers", default="3_30")
    w.add_argument("--reruns", type=int, default=20)
    w.add_argument("--guard", default="", help="channel offsets mod 32 left idle in tensors wider than 16 (Round A: 7,15,23,31, the input lanes); "
                                               "the stem gets _guard")
    w.add_argument("--mask", action="store_true", help="zero the weights of the faulty products (input channel 7 mod 8 to output offsets "
                                                       "16-31) without retraining; the stem gets _mask")
    w.add_argument("--read-back", type=int, default=0, help="plan_all.txt reads back the first N tensors and the answer (0: all)")
    w.add_argument("--grid", type=Path, help="zoo_export.py's .grid.json: keep the weights on their training grid where they fit")
    w.add_argument("--keep-sums", action="store_true", help="each kernel's tap sum within half a step of its float sum (Q8.keep_sums_v; "
                                                             "not in channels kept on a training grid)")
    p = sub.add_parser("proof")
    p.add_argument("out", type=Path)
    p.add_argument("stem")
    p.add_argument("--extra", nargs="*", default=[], help="more quant.txt files of the same network (its 720p numbers)")
    j = sub.add_parser("judge")
    j.add_argument("out", type=Path)
    j.add_argument("pulled", type=Path)
    j.add_argument("stem")
    j.add_argument("--dump", type=Path)
    c = sub.add_parser("check")
    c.add_argument("dev", type=Path)
    c.add_argument("in8", type=Path)
    c.add_argument("tensors", type=Path)
    c.add_argument("h", type=int)
    c.add_argument("w", type=int)
    i = sub.add_parser("inject")
    i.add_argument("out", type=Path)
    i.add_argument("stem")
    i.add_argument("model", type=Path)
    i.add_argument("--runs", type=int, default=20)
    i.add_argument("--seed", type=int, default=1)
    i.add_argument("--name", default="inject", help="round/<stem>/<name>.json and pictures <frame>_<name>_*")
    e = sub.add_parser("explain")
    e.add_argument("out", type=Path)
    e.add_argument("pulled", type=Path)
    e.add_argument("stem")
    e.add_argument("model", type=Path)
    e.add_argument("--draws", type=int, default=5)
    e.add_argument("--seed", type=int, default=1)
    e.add_argument("--control", type=int, default=3, help="the control channel class (mod in_mod)")
    e.add_argument("--min-eq", type=int, default=6, help="unclipped upper outputs a faulty pixel needs for the greedy fit")
    a = ap.parse_args()
    return {"write": write, "proof": proof, "judge": judge, "check": check, "inject": inject, "explain": explain}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
