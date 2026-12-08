# SPDX-License-Identifier: GPL-3.0-or-later
"""Qualcomm's AIMET model zoo super-resolution checkpoints (BSD-3-Clause: QuickSRNet Small, Medium and Large, SESR M5, M7 and M11,
XLSR, all 2x, their checkpoint_int8.pth, the weights after quantization-aware training) and ETDS's (ECNUSR/ETDS, Apache-2.0: M5C16,
M4C32, M6C32 and M7C48 2x, float, their inference form) as the lab's .cnn (cnn_export.py's format), folded from RGB to brightness,
for cnn_npu.py write.
  zoo_export.py show <checkpoint.pth>
  zoo_export.py export <checkpoint.pth> <quicksrnet|sesr|etds|xlsr> <out.cnn> [--encodings E] [--raw] [--equalize DUMP]
  zoo_export.py prove <checkpoint.pth> <quicksrnet|sesr|etds|xlsr> <out.cnn> <dump folder> <frame, e.g. 3_30> [--encodings E] [--raw]
The weights are taken on AIMET's grid: each parameter quantized and back with its encoding from the .encodings file beside the
checkpoint (its name with .encodings; --encodings another; --raw the shadow weights as stored). The checkpoints hold the shadow
weights of quantization-aware training, and the networks were trained through that grid (8-bit weights, one encoding an output
channel for QuickSRNet, one a tensor for SESR; 32-bit biases). QuickSRNet only works on it: on lab frame 3_30's truth, bicubic-
downscaled to 540p and doubled again (brightness PSNR, RGB network), QuickSRNet Small scores 25.36 dB with the shadow weights and
30.49 on the grid, bicubic 27.62 (2026-12-07). The activations' encodings are not applied (30.46 with them too).
export also writes <out>.grid.json beside the .cnn (not with --raw): for each convolution whose weights stay on AIMET's grid after
the fold (every unfolded layer, and the first layer, whose colour weights are summed: integers of the same scale), the grid's scale
of each output channel, keyed by the convolution's op index in the .cnn. cnn_npu.py write --grid keeps those weights on that grid
in 8 bits (its own scale a channel would round them again, by up to half a step), wherever the integers fit -128..127. The last
layer and the anchor are mixed over the colours (BT.709): no grid, so none is listed.
prove runs the zoo's RGB network in numpy on the frame's brightness as a grey picture (R = G = B = Y) and compares the brightness of
its answer with the folded .cnn's answer; it also scores both sub-pixel orders against the truth (only one gives a sane picture),
and, for a network with an anchor that clips (QuickSRNet Large), the clip before the anchor's sum instead of after it.

Reading: a .pth is a zip holding a pickle (archive/data.pkl) and the raw tensor bytes (archive/data/<key>). It is never torch.load-ed
or pickle.load-ed: a restricted Unpickler knows collections.OrderedDict, torch._utils._rebuild_tensor_v2 and torch.FloatStorage and
refuses every other global (the float32 .pth.tar archives also pickle an Adam optimizer: refused, not read). Tensors must be
contiguous float32; their bytes are read from the zip as little-endian float32.

The networks, from the zoo's aimet_zoo_torch/common/super_resolution/models.py and blocks.py (quic/aimet-model-zoo 1bd2bf5, read
2026-12-07):
- QuickSRNetSmall / QuickSRNetMedium at 2x: conv 3x3 3->32 and Hardtanh(0, 1), then 2 (Small) or 5 (Medium) times conv 3x3 32->32 and
  Hardtanh(0, 1); conv_last 3x3 32->12; Hardtanh(0, 1); PixelShuffle(2). No input-to-output connection.
- QuickSRNetLarge at 2x, from its checkpoint's tensors (its forward was not read): conv 3x3 3->64, then 11 times conv 3x3 64->64
  (Hardtanh(0, 1) after each, as the smaller two have), conv_last 3x3 64->12, and an input-to-output anchor, 'anchor.net', a 1x1 conv
  3->12 near the repeat (trained, on the grid, about -0.004..1.004, with a bias), added to conv_last; Hardtanh(0, 1); PixelShuffle(2).
  The clip is taken after the anchor's sum: conv_last is then a correction about zero (a clip before the sum would drop its negative
  half), and on lab frame 3_30 of the anti-aliased 540p dump (out_540_spp4d) that order scores 26.75 dB against the truth, the clip
  before the sum 26.67, the other sub-pixel order 25.74; the fold matches the RGB network to 1.2e-6 (2026-12-07). (The aliased dump
  out_540d decides nothing here: on it even Medium, with no anchor, scores its wrong sub-pixel order higher.)
- SESRRelease (collapsed; m = 5, 7 or 11): anchor, a 1x1 conv 3->12 that repeats each colour four times (frozen); conv_first 5x5
  3->16 and ReLU; m residual blocks, conv 3x3 16->16 and ReLU, each block's identity already in its centre tap; the sum of the last
  block and conv_first; conv_last 5x5 16->12; plus the anchor; PixelShuffle(2); no clip (the runner clips).
- XLSRRelease (the zoo's models.py at its release 59640d1, read 2026-12-07): residual, a conv 3x3 3->16 from the input (no
  activation); cnn.0 conv 3x3 3->32 and ReLU, cnn.2 conv 1x1 32->32; three GBlocks, each a grouped conv 3x3 (groups=4) and ReLU then a
  conv 1x1, no sum of their own; the concat of the GBlocks' 32 channels and the residual's 16; tail.0 conv 1x1 48->32 and ReLU; tail.2
  conv 3x3 32->12; PixelShuffle(2); Hardtanh(0, 1). One AIMET encoding a tensor for its 8-bit weights; its 32-bit biases' encodings
  have scale 0 (never set: on_grid keeps them as stored). Here the grouped convs are dense (zeros between the groups), and the concat
  and tail.0 are two convs (tail.0's first 32 inputs on the GBlocks' tensor, its last 16 on the residual's) and their sum; tail.0's ReLU
  is an identity conv after the sum, which cnn_npu.py makes the sum's own encoding (offset 0). The fold matches the RGB network (its
  real concat) to 1.1e-6 on frame 3_30.
- ETDSForInference (ECNUSR/ETDS's arch.py and converter.py, Chao et al., CVPR 2023): conv_first 3x3 and ReLU, m backbone convs 3x3 and
  ReLU (M5C16: 5, 16 wide; M4C32: 4, 32; M6C32: 6, 32; M7C48: 7, 48), conv_last 3x3 to 12 and ReLU, conv_clip 1x1 and ReLU,
  PixelShuffle(2). The last 3 channels of conv_first and of every backbone conv carry the picture (num_residual_feat 3): they read only
  each other (checks refuses a checkpoint where they read the features). converter.py writes conv_last as 1 - y (weights negated, bias
  1 - b) and conv_clip as -I with bias 1, so the two ReLUs clip y to 0..1; here conv_last is taken back as trained and the answer's
  0..1 encoding is that clip (checks requires conv_clip to be exactly -I and 1). The folds match the RGB networks to 1.4e-6.
  --equalize scales the picture channels to the features' range on a dump's calibration pictures (etds_equalize, exact in float).
  The 8-bit loss is mostly the picture channels' kernel sums drifting (cnn_npu.py write --keep-sums); on the lab's 13 frames at 540p
  (8 bits, float 26.76 / 26.76 dB) M5C16 scored 26.22 plain, 26.16 equalized, 26.57 with sums kept, 26.70 with both, and M4C32 25.97,
  26.56, 26.66 and 26.64. The exports use both (2026-12-07).
PyTorch weights [cout, cin, ky, kx] become [ky, kx, cin, cout]; padding is zeros (pad 0).

The fold (the lab's networks see brightness only; these were trained on RGB, DIV2K):
- the first convolution: its three colour weights summed, exact for a grey picture;
- the last: PixelShuffle's channel c * 4 + 2i + j is colour c of the sub-pixel (i, j); each sub-pixel's weights and bias are combined
  over the colours with BT.709 (0.2126, 0.7152, 0.0722), the brightness of the RGB answer. Exact before the clip: QuickSRNet clips each
  colour before the shuffle, the folded network clips the brightness once (prove counts the pixels where any colour clips);
- the anchor (SESR's and QuickSRNet Large's): a 1x1 conv 1->4 (act none) added to the last convolution; folded like the last layer
  (its colour inputs summed, its 12 outputs combined by BT.709), so with SESR's repeat weights it is the brightness itself plus the
  BT.709 mix of its bias (the checkpoints' anchor carries a trained bias of about 0.0018). The answer is that sum (cnn_npu.py accepts
  a last sum of 4 channels; its encoding, 0..1 in 255 steps, is QuickSRNet's clip).
  The AIMET encodings beside the SESR checkpoints list one sum after the blocks and one at the end, none a block: each block's
  identity is in its weights (the collapsed form), as the collapsed forward has it.
Run with py -3 -I -X utf8, the checkpoints in a folder of their own (downloaded data: only their numbers are read here).
"""
import argparse
import collections
import io
import json
import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cnn_export as cx  # noqa: E402

K709 = np.array([0.2126, 0.7152, 0.0722], np.float32)


# ---- reading -------------------------------------------------------------------------------------------------------------------

class _Tensor:
    def __init__(self, storage, offset, size, stride):
        self.storage, self.offset, self.size, self.stride = storage, offset, tuple(size), tuple(stride)


def _rebuild_tensor(storage, offset, size, stride, *rest):
    return _Tensor(storage, offset, size, stride)


class _FloatStorage:
    pass


# Safe by construction: every global the pickle names goes through find_class, which returns only the three harmless stand-ins
# above (no torch, no module import, no other callable), and storages come back as numpy views of the zip's raw bytes.
class _Restricted(pickle.Unpickler):
    def __init__(self, data, zf, root):
        super().__init__(io.BytesIO(data))
        self.zf, self.root = zf, root

    def find_class(self, module, name):
        allowed = {("collections", "OrderedDict"): collections.OrderedDict,
                   ("torch._utils", "_rebuild_tensor_v2"): _rebuild_tensor,
                   ("torch", "FloatStorage"): _FloatStorage}
        if (module, name) not in allowed:
            raise pickle.UnpicklingError(f"refused: {module}.{name}")
        return allowed[(module, name)]

    def persistent_load(self, pid):
        kind, stype, key, _location, numel = pid
        if kind != "storage" or stype is not _FloatStorage:
            raise pickle.UnpicklingError(f"refused storage {pid!r}")
        raw = self.zf.read(f"{self.root}/data/{key}")
        if len(raw) != 4 * numel:
            raise ValueError(f"storage {key}: {len(raw)} bytes for {numel} floats")
        return np.frombuffer(raw, "<f4")


def read_state(path):
    """The checkpoint's state_dict as {name: float32 array}."""
    with zipfile.ZipFile(path) as zf:
        pkl = [n for n in zf.namelist() if n.endswith("/data.pkl")]
        if len(pkl) != 1:
            raise ValueError(f"{path}: {len(pkl)} data.pkl")
        obj = _Restricted(zf.read(pkl[0]), zf, pkl[0][:-len("/data.pkl")]).load()
    sd = obj["state_dict"] if "state_dict" in obj else obj
    out = {}
    for k, t in sd.items():
        # a view (SESR's collapsed kernels are permuted): element (i0, i1, ...) at offset + sum(i * stride), all inside the storage
        if any(s < 0 for s in t.stride) or len(t.stride) != len(t.size):
            raise ValueError(f"{k}: strides {t.stride}")
        last = t.offset + sum((d - 1) * s for d, s in zip(t.size, t.stride)) if all(t.size) else t.offset
        if t.offset < 0 or last >= t.storage.size:
            raise ValueError(f"{k}: outside its storage")
        st = np.ascontiguousarray(t.storage[t.offset:last + 1], np.float32)
        out[k] = np.lib.stride_tricks.as_strided(st, shape=t.size, strides=[4 * s for s in t.stride], writeable=False).copy()
    return out


# ---- the networks --------------------------------------------------------------------------------------------------------------

def on_grid(sd, enc_path):
    """Every parameter the encodings name, quantized and back as AIMET's quantization-aware training ran it: one encoding a
    tensor, or one an output channel; value = (clip(round(x / scale) - offset, 0, 2^bits - 1) + offset) * scale."""
    enc = json.loads(Path(enc_path).read_text(encoding="utf-8"))["param_encodings"]
    out = dict(sd)
    for k, e in enc.items():
        x = sd[k]
        if all(c["scale"] == 0 for c in e):           # (XLSR's 32-bit biases: scale 0, never set; kept as stored)
            continue
        def qd(v, c):
            s, o, top = c["scale"], c["offset"], 2 ** c["bitwidth"] - 1
            return ((np.clip(np.round(v / s) - o, 0, top) + o) * s).astype(np.float32)
        if len(e) == 1:
            out[k] = qd(x, e[0])
        elif len(e) == x.shape[0]:
            out[k] = np.stack([qd(x[c], e[c]) for c in range(x.shape[0])])
        else:
            raise ValueError(f"{k}: {len(e)} encodings for shape {list(x.shape)}")
    return out


def hwio(w):
    """PyTorch [cout, cin, ky, kx] -> [ky, kx, cin, cout]."""
    return np.ascontiguousarray(w.transpose(2, 3, 1, 0))


def layers(sd, kind):
    """The RGB network as a list of (name, w [k, k, cin, cout], bias, act) in order, plus its anchor (SESR's, QuickSRNet Large's) or
    None."""
    if kind == "quicksrnet":
        idx = sorted({int(k.split(".")[1]) for k in sd if k.startswith("cnn.")})
        convs = [(f"cnn.{i}", hwio(sd[f"cnn.{i}.weight"]), sd[f"cnn.{i}.bias"], cx.HTANH) for i in idx]
        convs.append(("conv_last", hwio(sd["conv_last.weight"]), sd["conv_last.bias"], cx.NONE))
        anchor = (hwio(sd["anchor.net.weight"]), sd["anchor.net.bias"]) if "anchor.net.weight" in sd else None
        return convs, anchor
    if kind == "sesr":
        m = len({k.split(".")[1] for k in sd if k.startswith("residual_block.")})
        convs = [("conv_first", hwio(sd["conv_first.conv_expand.weight"]), sd["conv_first.conv_expand.bias"], cx.RELU)]
        convs += [(f"residual_block.{i}", hwio(sd[f"residual_block.{i}.conv_expand.weight"]),
                   sd[f"residual_block.{i}.conv_expand.bias"], cx.RELU) for i in range(m)]
        convs.append(("conv_last", hwio(sd["conv_last.conv_expand.weight"]), sd["conv_last.conv_expand.bias"], cx.NONE))
        return convs, (hwio(sd["anchor.net.weight"]), sd["anchor.net.bias"])
    if kind == "etds":
        # ETDSForInference: its conv_last holds 1 - y (weights negated, bias 1 - b) and conv_clip (-I, bias 1) turns relu(1 - y) back
        # into y clipped to 0..1 (converter.py). The two as one: conv_last's weights and bias as trained, the answer's 0..1 encoding the clip
        m = len({k.split(".")[1] for k in sd if k.startswith("backbone_convs.")})
        convs = [("conv_first", hwio(sd["conv_first.weight"]), sd["conv_first.bias"], cx.RELU)]
        convs += [(f"backbone_convs.{i}", hwio(sd[f"backbone_convs.{i}.weight"]), sd[f"backbone_convs.{i}.bias"], cx.RELU)
                  for i in range(m)]
        convs.append(("conv_last", hwio(-sd["conv_last.weight"]), (1 - sd["conv_last.bias"]).astype(np.float32), cx.NONE))
        return convs, None
    raise SystemExit(f"kind {kind}: quicksrnet, sesr or etds (xlsr has its own graph: xlsr_parts)")


def xlsr_parts(sd):
    """XLSRRelease's convolutions by name as (w [k, k, cin, cout], bias): the GBlocks' grouped 3x3 (groups=4: output channel o reads the
    8 inputs of its group o // 8) made dense, zeros between the groups."""
    def dense(key, groups=4):
        w = sd[key + ".weight"]                       # [cout, cin / groups, k, k]
        cout, per, k, _ = w.shape
        full = np.zeros((cout, per * groups, k, k), np.float32)
        for o in range(cout):
            g = o // (cout // groups)
            full[o, g * per:(g + 1) * per] = w[o]
        return hwio(full), sd[key + ".bias"]
    p = {key: (hwio(sd[key + ".weight"]), sd[key + ".bias"]) for key in ("residual", "cnn.0", "cnn.2", "tail.0", "tail.2")}
    for g in (3, 4, 5):
        p[f"cnn.{g}.net.0"] = dense(f"cnn.{g}.net.0")
        p[f"cnn.{g}.net.2"] = (hwio(sd[f"cnn.{g}.net.2.weight"]), sd[f"cnn.{g}.net.2.bias"])
    return p


def xlsr_ops(sd):
    """XLSR folded to brightness as the lab's .cnn ops, each convolution with the name of its weights ('key', for the grid):
    residual (3x3 -> 16) and cnn.0 (3x3 -> 32, ReLU) both read the brightness; cnn.2 (1x1); three GBlocks (dense 3x3 and ReLU, 1x1);
    the concat and tail.0 (1x1 48 -> 32) as two convolutions, tail.0's first 32 inputs on the GBlocks' tensor (torch.cat's order) and
    its last 16 on the residual's, summed, then its ReLU as an identity convolution after the sum (cnn_npu.py makes it the sum's own
    encoding, which starts at 0); tail.2 (3x3 -> 12) folded to the 2x2 brightness. Every tensor is one the zoo's quantization-aware
    training quantized too, but for the two halves of tail.0 (one sum there)."""
    p = xlsr_parts(sd)
    ops = []

    def conv(src, w, b, act, key=None):
        ops.append({"type": cx.CONV, "src": src, "w": np.ascontiguousarray(w, np.float32), "bias": np.asarray(b, np.float32),
                    "act": act, "pad": cx.ZERO, "key": key})
        return len(ops)                               # its tensor (tensor 0 is the input)
    r = conv(0, p["residual"][0].sum(axis=2, keepdims=True), p["residual"][1], cx.NONE, "residual")
    x = conv(0, p["cnn.0"][0].sum(axis=2, keepdims=True), p["cnn.0"][1], cx.RELU, "cnn.0")
    x = conv(x, *p["cnn.2"], cx.NONE, "cnn.2")
    for g in (3, 4, 5):
        x = conv(x, *p[f"cnn.{g}.net.0"], cx.RELU, f"cnn.{g}.net.0")
        x = conv(x, *p[f"cnn.{g}.net.2"], cx.NONE, f"cnn.{g}.net.2")
    w0, b0 = p["tail.0"]
    a = conv(x, w0[:, :, :32], b0, cx.NONE, "tail.0")
    c = conv(r, w0[:, :, 32:], np.zeros_like(b0), cx.NONE, "tail.0")
    ops.append({"type": cx.ADD, "a": a, "b": c})
    s = conv(len(ops), np.eye(32, dtype=np.float32)[None, None], np.zeros(32, np.float32), cx.RELU)
    w2, b2 = fold_last(*p["tail.2"])
    conv(s, w2, b2, cx.NONE, "tail.2")
    return ops, len(ops) - 1


def xlsr_rgb_forward(sd, y):
    """The zoo's XLSR on a grey picture (R = G = B = y), float32, as its forward has it (the concat as a concat): the 12 channels before
    the shuffle and the clip."""
    p = xlsr_parts(sd)
    x = np.repeat(np.asarray(y, np.float32)[..., None], 3, axis=2)
    r = cx.conv2d(x, *p["residual"], cx.ZERO)
    t = np.maximum(cx.conv2d(x, *p["cnn.0"], cx.ZERO), 0)
    t = cx.conv2d(t, *p["cnn.2"], cx.ZERO)
    for g in (3, 4, 5):
        t = np.maximum(cx.conv2d(t, *p[f"cnn.{g}.net.0"], cx.ZERO), 0)
        t = cx.conv2d(t, *p[f"cnn.{g}.net.2"], cx.ZERO)
    t = np.maximum(cx.conv2d(np.concatenate([t, r], axis=2), *p["tail.0"], cx.ZERO), 0)
    return cx.conv2d(t, *p["tail.2"], cx.ZERO)


ETDS_CARRIERS = 3      # num_residual_feat in ETDS's configs: the picture's own channels, the last of conv_first and of each backbone conv
CALIB = "0:19,1:29,2:19,3:29"   # cnn_npu.py write's calibration pictures (scene:frame)


def etds_equalize(ops, ys, pct=99.99):
    """ETDS's picture channels (the last 3 of conv_first and of each backbone conv; they read only each other) scaled up to the range of
    the features beside them, and the weights that read them (the next layer's) scaled down by as much. In float that is the same
    network: a ReLU passes a positive factor. In 8 bits those channels then get the features' steps, not a sliver of them (one encoding
    a tensor), and the weights reading them shrink below the features' own, so no output channel's weight scale grows. ops: to_ops's
    ETDS chain, folded (changed in place, new arrays); ys: brightness pictures, measured as cnn_npu.py write calibrates (each
    picture's percentile, the largest over the pictures). Returns the factors, [layer][picture channel]."""
    m = len(ops) - 1                                  # ops[0 .. m-1]: the ReLU layers; ops[m]: conv_last
    hi_f, hi_c = np.zeros(m), np.zeros((m, ETDS_CARRIERS))
    for y in ys:
        t = np.asarray(y, np.float32)[..., None]
        for i, op in enumerate(ops[:-1]):
            t = np.maximum(cx.conv2d(t, op["w"], op["bias"], cx.ZERO), 0)
            c = t.shape[2] - ETDS_CARRIERS
            hi_f[i] = max(hi_f[i], float(np.percentile(t[..., :c], pct)))
            for j in range(ETDS_CARRIERS):
                hi_c[i, j] = max(hi_c[i, j], float(np.percentile(t[..., c + j], pct)))
    ks = []
    for i in range(m):
        c = ops[i]["w"].shape[3] - ETDS_CARRIERS
        k = np.ones(ops[i]["w"].shape[3], np.float32)
        k[c:] = np.where(hi_c[i] > 1e-6, hi_f[i] / np.maximum(hi_c[i], 1e-6), 1.0)
        ops[i]["w"], ops[i]["bias"] = ops[i]["w"] * k, ops[i]["bias"] * k
        ops[i + 1]["w"] = ops[i + 1]["w"] / k[None, None, :, None]
        ks.append([round(float(v), 4) for v in k[c:]])
    return ks


def calib_pictures(dump, frames=CALIB):
    """The brightness of the calibration pictures, as cnn_npu.py write reads them (rounded to 8 bits)."""
    import cnn_npu
    out = []
    for item in frames.split(","):
        sc, t = item.split(":")
        y = cnn_npu.brightness(Path(dump) / f"{sc}_{int(t):02d}_in.ppm")
        out.append((np.round(y * 255) / 255).astype(np.float32))
    return out


def checks(sd, kind):
    """What the structure assumes, measured: an anchor is the repeat (colour c into channels 4c..4c+3: exactly for SESR, near it for
    QuickSRNet Large) and each SESR residual block's identity sits in its centre tap; the first layer reads 3 colours and the last
    writes 12. ETDS: conv_clip is exactly -I with bias 1 (the clip the answer's encoding takes over), and its picture channels read
    only each other. XLSR: the shapes its forward needs."""
    if kind == "xlsr":
        p = xlsr_parts(sd)
        out = {"widths": {k: int(v[0].shape[3]) for k, v in p.items()}, "kernels": {k: int(v[0].shape[0]) for k, v in p.items()}}
        if (p["residual"][0].shape[2:], p["cnn.0"][0].shape[2:], p["tail.0"][0].shape[2:], p["tail.2"][0].shape[3]) != ((3, 16), (3, 32), (48, 32), 12):
            raise SystemExit(f"XLSR shapes not as its forward has them: {out}")
        return out
    convs, anchor = layers(sd, kind)
    if kind == "etds":
        cw, cb = sd["conv_clip.weight"], sd["conv_clip.bias"]
        if not (cw.shape == (12, 12, 1, 1) and np.array_equal(cw[:, :, 0, 0], -np.eye(12, dtype=np.float32)) and np.all(cb == 1)):
            raise SystemExit("ETDS conv_clip is not -I with bias 1: not the inference form converter.py writes")
        for name, w, _, _ in convs[1:-1]:             # the picture channels read nothing but each other (what etds_equalize needs)
            c = w.shape[3] - ETDS_CARRIERS
            if np.any(w[:, :, :c, c:]):
                raise SystemExit(f"ETDS {name}: its last {ETDS_CARRIERS} channels read the features too")
    out = {"first_cin": int(convs[0][1].shape[2]), "last_cout": int(convs[-1][1].shape[3]),
           "widths": [int(c[1].shape[3]) for c in convs], "kernels": [int(c[1].shape[0]) for c in convs]}
    if anchor is not None:
        w, b = anchor
        want = np.zeros((1, 1, 3, 12), np.float32)
        for c in range(3):
            want[0, 0, c, 4 * c:4 * c + 4] = 1
        out["anchor_weights_are_repeat"] = bool(np.array_equal(w, want))
        out["anchor_largest_difference_from_repeat"] = round(float(np.abs(w - want).max()), 6)
        out["anchor_bias"] = [round(float(b.min()), 6), round(float(b.max()), 6)]
    if kind == "sesr":
        diag, off = [], []
        for name, w, _, _ in convs[1:-1]:
            centre = w[1, 1]
            diag.append(float(np.mean(np.diag(centre))))
            off.append(float(np.mean(centre[~np.eye(centre.shape[0], dtype=bool)])))
        out["residual_centre_diag_mean"] = round(float(np.mean(diag)), 3)
        out["residual_centre_offdiag_mean"] = round(float(np.mean(off)), 4)
        out["residual_centre_diag_min"] = round(float(np.min([np.min(np.diag(c[1][1, 1])) for c in convs[1:-1]])), 3)
    return out


def fold_last(w, b, order="crd"):
    """[k, k, cin, 12], [12] -> [k, k, cin, 4], [4]: BT.709 over the colours of each sub-pixel. crd: channel c * 4 + s (PixelShuffle);
    dcr: channel s * 3 + c (only for prove's order check)."""
    idx = (lambda c, s: c * 4 + s) if order == "crd" else (lambda c, s: s * 3 + c)
    w4 = np.zeros(w.shape[:3] + (4,), np.float32)
    b4 = np.zeros(4, np.float32)
    for s in range(4):
        for c in range(3):
            w4[..., s] += K709[c] * w[..., idx(c, s)]
            b4[s] += K709[c] * b[idx(c, s)]
    return w4, b4


def to_ops(sd, kind):
    if kind == "xlsr":
        return xlsr_ops(sd)
    convs, anchor = layers(sd, kind)
    ops = []
    for i, (name, w, b, act) in enumerate(convs):
        if i == 0:
            w = w.sum(axis=2, keepdims=True)          # grey input: the three colours' weights summed
        if i == len(convs) - 1:
            w, b = fold_last(w, b)
        ops.append({"type": cx.CONV, "src": len(ops), "w": w, "bias": b, "act": act, "pad": cx.ZERO})
        if kind == "sesr" and i == len(convs) - 2:   # the sum of the last residual block and conv_first (tensor 1)
            ops.append({"type": cx.ADD, "a": len(ops), "b": 1})
    if anchor is not None:
        last = len(ops)                               # tensor of conv_last
        aw, ab = fold_last(anchor[0].sum(axis=2, keepdims=True), anchor[1])
        ops.append({"type": cx.CONV, "src": 0, "w": aw, "bias": ab, "act": cx.NONE, "pad": cx.ZERO})
        ops.append({"type": cx.ADD, "a": last, "b": len(ops)})
    return ops, len(ops) - 1


def grid(sd, kind, enc_path):
    """The .grid.json content (see the top): {op index in the .cnn: [scale of each output channel]} for the convolutions that stay
    on AIMET's grid after the fold: every conv but the last (the first's summed colour weights are integers of the same scale);
    one encoding a tensor gives every channel its scale."""
    enc = json.loads(Path(enc_path).read_text(encoding="utf-8"))["param_encodings"]
    ops, _ = to_ops(sd, kind)
    out = {}
    if kind == "xlsr":                                # one encoding a tensor: tail.0's halves keep it, tail.2 is mixed (BT.709)
        for i, op in enumerate(ops):
            key = op.get("key")
            if op["type"] == cx.CONV and key and key != "tail.2":
                e = enc[key + ".weight"]
                if len(e) != 1:
                    raise ValueError(f"{key}: {len(e)} encodings, one expected")
                out[str(i)] = [float(e[0]["scale"])] * int(op["w"].shape[3])
        return out
    convs, _ = layers(sd, kind)
    conv_ops = [i for i, op in enumerate(ops) if op["type"] == cx.CONV]
    for j, (name, w, _, _) in enumerate(convs[:-1]):
        key = name + (".weight" if kind == "quicksrnet" else ".conv_expand.weight")
        e = enc[key]
        cout = w.shape[3]
        if len(e) not in (1, cout):
            raise ValueError(f"{key}: {len(e)} encodings for {cout} channels")
        out[str(conv_ops[j])] = [float(e[c if len(e) > 1 else 0]["scale"]) for c in range(cout)]
    return out


def rgb_forward(sd, kind, y, clip_before_anchor=False):
    """The zoo's RGB network on a grey picture (R = G = B = y), float32: the 12 channels before the clip and the shuffle.
    clip_before_anchor: conv_last clipped to 0..1 before the anchor is added (the other order, for prove)."""
    if kind == "xlsr":
        return xlsr_rgb_forward(sd, y)
    convs, anchor = layers(sd, kind)
    x = np.repeat(np.asarray(y, np.float32)[..., None], 3, axis=2)
    t, first = x, None
    for i, (name, w, b, act) in enumerate(convs):
        t = cx.conv2d(t, w, b, cx.ZERO)
        if act == cx.RELU:
            t = np.maximum(t, 0)
        elif act == cx.HTANH:
            t = np.clip(t, 0, 1)
        if i == 0:
            first = t
        if kind == "sesr" and i == len(convs) - 2:
            t = t + first
    if anchor is not None:
        if clip_before_anchor:
            t = np.clip(t, 0, 1)
        t = t + cx.conv2d(x, anchor[0], anchor[1], cx.ZERO)
    return t


def combine(o12, order, clip_first):
    o = np.clip(o12, 0, 1) if clip_first else o12
    idx = (lambda c, s: c * 4 + s) if order == "crd" else (lambda c, s: s * 3 + c)
    return np.stack([sum(K709[c] * o[..., idx(c, s)] for c in range(3)) for s in range(4)], axis=2)


def psnr(a, b):
    return round(float(10 * np.log10(1 / max(float(np.mean((a - b) ** 2)), 1e-12))), 3)


# ---- main ----------------------------------------------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show")
    s.add_argument("pth", type=Path)
    for name in ("export", "prove"):
        s = sub.add_parser(name)
        s.add_argument("pth", type=Path)
        s.add_argument("kind", choices=["quicksrnet", "sesr", "etds", "xlsr"])
        s.add_argument("cnn", type=Path)
        if name == "prove":
            s.add_argument("dump", type=Path)
            s.add_argument("frame")
        s.add_argument("--encodings", type=Path)
        s.add_argument("--raw", action="store_true", help="the shadow weights as stored, not on AIMET's grid")
        if name == "export":
            s.add_argument("--equalize", type=Path, metavar="DUMP", help="ETDS: its picture channels scaled to the features' range "
                                                                          "(etds_equalize), measured on this dump's calibration pictures")
    a = ap.parse_args()
    sd = read_state(a.pth)
    enc_path = a.encodings or a.pth.with_suffix(".encodings")
    aimet = a.cmd != "show" and not a.raw and a.kind != "etds"   # (ETDS: float weights, no quantization-aware training, no grid)
    if aimet:
        sd = on_grid(sd, enc_path)
    if a.cmd == "show":
        for k, v in sd.items():
            print(f"{k}: {list(v.shape)} min {v.min():.4g} max {v.max():.4g}")
        return 0
    if a.cmd == "export":
        ops, out = to_ops(sd, a.kind)
        factors = None
        if a.equalize:
            if a.kind != "etds":
                raise SystemExit("--equalize is for ETDS's picture channels")
            factors = etds_equalize(ops, calib_pictures(a.equalize))
        a.cnn.parent.mkdir(parents=True, exist_ok=True)
        cx.write_cnn(a.cnn, [{k: v for k, v in op.items() if k != "key"} for op in ops], out)
        back, bout = cx.read_cnn(a.cnn)
        gp = a.cnn.with_suffix(".grid.json")
        if not aimet:
            gp.unlink(missing_ok=True)               # (the shadow weights, and ETDS's, are on no grid)
        else:
            gp.write_text(json.dumps({"encodings": enc_path.name, "convs": grid(sd, a.kind, enc_path)}), encoding="utf-8")
        print(json.dumps({"cnn": a.cnn.name, "grid": aimet, "ops": len(back), "out_op": bout, "macs_per_pixel": cx.macs(back),
                          **({"picture_channel_factors": factors} if factors else {}),
                          **checks(sd, a.kind)}))
        return 0
    import cnn_npu                                   # prove: the lab's brightness and truth, as cnn_npu.py write reads them
    y = cnn_npu.brightness(a.dump / f"{a.frame}_in.ppm")
    y = (np.round(y * 255) / 255).astype(np.float32)
    truth = cnn_npu.brightness(a.dump / f"{a.frame}_truth.ppm")
    ops, out = cx.read_cnn(a.cnn)
    f4 = cx.forward(ops, out, y)
    o12 = rgb_forward(sd, a.kind, y)
    clip_first = a.kind != "sesr"                  # QuickSRNet, ETDS and XLSR clip each colour; SESR does not clip
    ref = combine(o12, "crd", False)
    clipped = ((o12 < 0) | (o12 > 1)).any(axis=2) if clip_first else np.zeros(y.shape, bool)
    rep = {"frame": a.frame, "fold_max_abs_diff": float(np.abs(f4 - ref).max()),
           "pixels_where_a_colour_clips": round(float(clipped.mean()), 6),
           "psnr_vs_truth": {"folded (.cnn)": psnr(cnn_npu.up(np.clip(f4, 0, 1)), truth),
                             "rgb, crd order": psnr(cnn_npu.up(np.clip(combine(o12, "crd", clip_first), 0, 1)), truth),
                             "rgb, dcr order": psnr(cnn_npu.up(np.clip(combine(o12, "dcr", clip_first), 0, 1)), truth)}}
    if a.kind == "quicksrnet" and layers(sd, a.kind)[1] is not None:   # QuickSRNet Large: the clip before the anchor's sum instead
        o12b = rgb_forward(sd, a.kind, y, clip_before_anchor=True)
        rep["psnr_vs_truth"]["rgb, crd order, clip before the anchor"] = psnr(cnn_npu.up(np.clip(combine(o12b, "crd", True), 0, 1)), truth)
    print(json.dumps(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
