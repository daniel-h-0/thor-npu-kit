# SPDX-License-Identifier: GPL-3.0-or-later
"""Single-picture 2x upscaling networks (mpv/libplacebo user shaders: the ArtCNN family, FSRCNNX and the older FSRCNN; and
ArtCNN's ONNX-only models) turned into a ".cnn" file (this folder's network format, which cnn_npu.py and cnn_plan.py read), with a
numpy forward of that file and a check against libplacebo itself.
  cnn_export.py export <shader.glsl | model.onnx> <out.cnn>
  cnn_export.py all <nets folder> <out folder>          every exportable shader / ONNX model to <stem>.cnn, plus nets.txt
  cnn_export.py check <nets folder> <cnn folder> --frames A_in.ppm [B_in.ppm ...] [--work DIR] [--ffmpeg PATH] [--only STEM ...]
                      [--artcnn-int8 artcnn_int8.py] [--rgba 3_30_in.rgba --size 1280x720 --refs DIR]
Run with py -3 -I -X utf8: the shader and ONNX files are downloaded data, only parsed here (regular expressions over the pass
text; a hand-written protobuf reader for ONNX; nothing of them is executed).
An .onnx next to a .glsl of the same stem is not exported (the shader is); check compares the two exports instead.

The ".cnn" format (little-endian): char magic[4] = "CNN1"; uint32 n_ops; uint32 out_op. Tensor 0 is the input brightness (1 channel,
BT.709 luma of the encoded values, 0..1); tensor i + 1 is the output of op i. Each op starts with uint32 type:
  1 conv: uint32 src, k, cin, cout, act (0 none, 1 ReLU, 2 PReLU, 3 Hardtanh(0, 1): clipped to 0..1, QuickSRNet's activation;
          not every reader takes 3), pad (0 zeros outside the picture, 1 the edge pixel repeated);
          float32 w[k*k*cin*cout] in order ((ky*k + kx)*cin + ci)*cout + co, tap (ky, kx) reading pixel (x + kx - k/2, y + ky - k/2);
          float32 bias[cout]; float32 alpha[cout] for PReLU only (y = x >= 0 ? x : alpha*x).
  2 add:  uint32 a, b (same channel count, out = a + b).
The answer is op out_op's output: 4 channels at the input's size, channel 2r + c = the doubled picture's pixel (2y + r, 2x + c).

How the shaders map onto those two ops:
- Every pass writes one 4-channel texture; sibling passes that read the same tensors with the same activation become one conv whose
  output channels are the passes' textures in pass order (the format has no concatenation, so a layer is always one op). A texture
  name that a later pass saves again (FSRCNN's MODEL1/MODEL21 ping-pong) is resolved to its latest writer at each pass.
- A read of a sum of two textures (ArtCNN's long skip, conv2d_5 + conv2d) becomes an add op feeding the conv.
- A pass that adds a texture after its convolution and then applies PReLU (FSRCNNX's "sub-band residuals") becomes conv (no
  activation), add, then a 1x1 identity conv that carries the PReLU: add has no activation, and an identity conv is exact in float.
- The passes that only sum partial results (old FSRCNN's split sub-pixel convolution, ArtCNN C4F64's two halves of its last layer)
  and the last linear convolution are folded into one last conv, with any aggregation bias added to its bias.
- The aggregation/depth-to-space order is made 2r + c: FSRCNNX indexes [index.x*2 + index.y], so its last conv's outputs 1 and 2
  swap; ArtCNN and the old FSRCNN already index [i.y*2 + i.x]. An //!OFFSET ox oy on the aggregation (old FSRCNN: -1 -1) moves
  the image libplacebo shows by that many pixels of the doubled picture; it becomes a re-indexed, wider last conv (5x5 -> 7x7).
- Padding: libplacebo binds every hook texture with PL_TEX_ADDRESS_CLAMP (src/shaders/custom_mpv.c, bind_pass_tex), so passes that
  sample through NAME_texOff/NAME_tex see the edge pixel repeated: pad 1. ArtCNN's compute passes read with texelFetch outside the
  texture, which GLSL leaves undefined; on this PC's Vulkan driver they read zeros (measured by `check`, which scores both pad modes
  in the border band): pad 0, as in the Keras model the weights come from.
- ONNX (ArtCNN's tf2onnx exports: C16F64, and the R-series up to release v1.2.3, before they moved to SiLU): Conv (OIHW weights,
  stride/dilation 1, group 1, odd square kernel with SAME or k//2 zero pads: pad 0) -> conv; a Relu whose input is a conv's only
  use -> that conv's ReLU, any other Relu -> a 1x1 identity conv with ReLU; Add -> add; DepthToSpace(2) of a 4-channel tensor is
  the answer (DCR and CRD agree for one output channel: channel i*2 + j -> (2y + i, 2x + j), already 2r + c); Clip/Min/Max to
  0..1 after it is the runner's own clip; Reshape/Squeeze/Unsqueeze/Transpose only on single-channel tensors (layout only).
Not expressible: anything with SiLU (ArtCNN R4F32 and its DN, and R8F64/R16F96 from v1.3.0 on: a third activation code would be
needed, x / (1 + exp(-x))), and ArtCNN R4F32_YCbCr, which reads all three planes (NATIVE) and is not a luma-only network.
"""
import argparse
import hashlib
import importlib.util
import re
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

K709 = np.array([0.2126, 0.7152, 0.0722], np.float32)
CONV, ADD = 1, 2
NONE, RELU, PRELU, HTANH = 0, 1, 2, 3
ZERO, EDGE = 0, 1

FAMILIES = ("ArtCNN", "FSRCNNX", "FSRCNN")
NAMES = {
    "ArtCNN_C4F8": "ArtCNN C4F8 (2024-09)",
    "ArtCNN_C4F8_DS": "ArtCNN C4F8 DS (2024-09, denoise + sharpen)",
    "ArtCNN_C4F16": "ArtCNN C4F16",
    "ArtCNN_C4F16_DN": "ArtCNN C4F16 DN (denoise, soft)",
    "ArtCNN_C4F16_DS": "ArtCNN C4F16 DS (denoise, sharp)",
    "ArtCNN_C4F32": "ArtCNN C4F32",
    "ArtCNN_C4F32_DN": "ArtCNN C4F32 DN (denoise, soft)",
    "ArtCNN_C4F32_DS": "ArtCNN C4F32 DS (denoise, sharp)",
    "ArtCNN_C4F64_Test": "ArtCNN C4F64 (2024-03 test)",
    "ArtCNN_C16F64": "ArtCNN C16F64 (2024-09, ONNX only)",
    "ArtCNN_C16F64_DS": "ArtCNN C16F64 DS (2024-09, denoise + sharpen, ONNX only)",
    "ArtCNN_R8F64_ReLU": "ArtCNN R8F64 ReLU (v1.2.3, ONNX only)",
    "ArtCNN_R8F64_DS_ReLU": "ArtCNN R8F64 DS ReLU (v1.2.3, denoise + sharpen, ONNX only)",
    "ArtCNN_R16F96_ReLU": "ArtCNN R16F96 ReLU (v1.2.3, ONNX only)",
    "FSRCNNX_x2_8-0-4-1": "FSRCNNX 8-0-4-1",
    "FSRCNNX_x2_16-0-4-1": "FSRCNNX 16-0-4-1",
    "FSRCNNX_x2_16-0-4-1_enhance": "FSRCNNX 16-0-4-1 enhance",
    "FSRCNNX_x2_16-0-4-1_anime_enhance": "FSRCNNX 16-0-4-1 anime enhance (= anime distort)",
    "FSRCNNX_x2_16-0-4-1_distort": "FSRCNNX 16-0-4-1 distort",
    "FSRCNNX_x2_16-0-4-1_anime_distort": "FSRCNNX 16-0-4-1 anime enhance (= anime distort)",
    "FSRCNN_x2_r2_8-0-2": "FSRCNN 8-0-2 r2",
    "FSRCNN_x2_r2_16-0-2": "FSRCNN 16-0-2 r2",
    "FSRCNN_x2_r1_32-0-2": "FSRCNN 32-0-2 r1",
    "FSRCNN_x2_r2_32-0-2": "FSRCNN 32-0-2 r2",
    "FSRCNN_32-8-4_x2": "FSRCNN 32-8-4",
}


class NotExpressible(Exception):
    """The network needs something the two ops cannot express."""


# ----------------------------------------------------------------------------------------------------------------- the format

def write_cnn(path, ops, out_op):
    b = bytearray(b"CNN1" + struct.pack("<II", len(ops), out_op))
    for op in ops:
        if op["type"] == ADD:
            b += struct.pack("<III", ADD, op["a"], op["b"])
            continue
        w = np.asarray(op["w"], np.float32)
        k, _, cin, cout = w.shape
        b += struct.pack("<7I", CONV, op["src"], k, cin, cout, op["act"], op["pad"])
        b += w.astype("<f4").tobytes() + np.asarray(op["bias"], "<f4").tobytes()
        if op["act"] == PRELU:
            b += np.asarray(op["alpha"], "<f4").tobytes()
    Path(path).write_bytes(bytes(b))


def read_cnn(path):
    b = Path(path).read_bytes()
    if b[:4] != b"CNN1":
        raise ValueError(f"{path}: not a CNN1 file")
    n, out_op = struct.unpack_from("<II", b, 4)
    i, ops = 12, []
    for _ in range(n):
        (t,) = struct.unpack_from("<I", b, i)
        if t == ADD:
            _, a, c = struct.unpack_from("<III", b, i)
            ops.append({"type": ADD, "a": a, "b": c})
            i += 12
            continue
        if t != CONV:
            raise ValueError(f"{path}: op type {t}")
        _, src, k, cin, cout, act, pad = struct.unpack_from("<7I", b, i)
        i += 28
        w = np.frombuffer(b, "<f4", k * k * cin * cout, i).reshape(k, k, cin, cout)
        i += 4 * w.size
        bias = np.frombuffer(b, "<f4", cout, i)
        i += 4 * cout
        alpha = None
        if act == PRELU:
            alpha = np.frombuffer(b, "<f4", cout, i)
            i += 4 * cout
        ops.append({"type": CONV, "src": src, "w": w, "bias": bias, "act": act, "pad": pad, "alpha": alpha})
    if i != len(b):
        raise ValueError(f"{path}: {len(b) - i} bytes left over")
    return ops, out_op


def macs(ops):
    """Multiply-adds per input pixel: every conv in the file, identity convs included (adds are not counted)."""
    return int(sum(op["w"].size for op in ops if op["type"] == CONV))


def conv2d(x, w, b, pad):
    """x [H, W, cin] float32, w [k, k, cin, cout]; tap (ky, kx) reads (y + ky - k//2, x + kx - k//2)."""
    k = w.shape[0]
    h, wd, cin = x.shape
    r = k // 2
    xp = np.pad(x, ((r, r), (r, r), (0, 0)), mode="edge" if pad == EDGE else "constant") if r else x
    y = np.broadcast_to(np.asarray(b, np.float32), (h, wd, w.shape[3])).copy()
    for ky in range(k):
        for kx in range(k):
            if np.any(w[ky, kx]):
                y += xp[ky:ky + h, kx:kx + wd].reshape(-1, cin).dot(w[ky, kx]).reshape(h, wd, -1)
    return y


def forward(ops, out_op, y, flip_pad=False, half=False):
    """y: brightness [H, W] (0..1). Returns op out_op's output [H, W, 4]. flip_pad: every k > 1 conv with the other pad mode.
    half: every op's output cut to float16 toward zero, as libplacebo's pass textures hold it on this PC (check uses it to
    explain the residual; the GPU runner does not do this)."""
    last = {}
    for i, op in enumerate(ops):
        for t in ((op["src"],) if op["type"] == CONV else (op["a"], op["b"])):
            last[t] = i
    t = {0: np.asarray(y, np.float32)[..., None]}
    for i, op in enumerate(ops):
        if op["type"] == ADD:
            out = t[op["a"]] + t[op["b"]]
        else:
            pad = op["pad"] ^ 1 if flip_pad and op["w"].shape[0] > 1 else op["pad"]
            out = conv2d(t[op["src"]], op["w"], op["bias"], pad)
            if op["act"] == RELU:
                out = np.maximum(out, 0)
            elif op["act"] == PRELU:
                out = np.where(out >= 0, out, out * op["alpha"])
            elif op["act"] == HTANH:
                out = np.clip(out, 0, 1)
        t[i + 1] = half16(out) if half else out.astype(np.float32, copy=False)
        if i == out_op:
            return t[i + 1]
        for k in [k for k, v in last.items() if v == i]:
            t.pop(k, None)
    raise ValueError("out_op never reached")


def half16(x):
    """float32 -> the nearest float16 toward zero (the low 13 mantissa bits cleared; float16's subnormals ignored)."""
    return (np.ascontiguousarray(x, np.float32).view(np.uint32) & np.uint32(0xFFFFE000)).view(np.float32)


def picture(ans):
    """[H, W, 4] answer -> [2H, 2W] doubled brightness, clipped to 0..1 (as the GPU runner does)."""
    h, w, _ = ans.shape
    out = np.empty((2 * h, 2 * w), np.float32)
    for ch in range(4):
        out[ch // 2::2, ch % 2::2] = ans[..., ch]
    return np.clip(out, 0, 1)


# ----------------------------------------------------------------------------------------------------------------- parsing

NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
NL = rf"\s*{NUM}(?:\s*,\s*{NUM})*\s*"
OFF = r"vec2\(\s*(-?\d+(?:\.0*)?)\s*,\s*(-?\d+(?:\.0*)?)\s*\)|0(?:\.0)?"
ZERO4 = r"vec4\(0(?:\.0)?\)"


def nums(s):
    return [float(v) for v in re.findall(NUM, s)]


def off(m, i):
    """(dx, dy) from an OFF match whose two groups start at index i (texOff(0) leaves them None)."""
    return (0, 0) if m.group(i) is None else (int(float(m.group(i))), int(float(m.group(i + 1))))


class Node:
    """One pass: out[co] = act(bias[co] + sum w * read(src, ci, y + dy, x + dx) + resid[co]); kind 'sum' adds whole textures,
    kind 'out' is the aggregation / depth-to-space at 2x (sources summed, plus a scalar bias, then interleaved)."""

    def __init__(self, name, kind="conv"):
        self.name, self.kind = name, kind
        self.bias = np.zeros(4)
        self.terms = []          # (src: tuple of node ids summed, ci, co, dy, dx, w)
        self.resid = []          # node ids added after the convolution, channel for channel
        self.act, self.alpha, self.pad = NONE, None, None
        self.sum, self.scalar, self.order, self.offset = [], 0.0, "yx", (0.0, 0.0)


def split_passes(text):
    """[(header dict, body text)], header: DESC, HOOK, BIND list, SAVE, WIDTH, HEIGHT, OFFSET, COMPUTE."""
    passes, hdr, body = [], None, []
    for line in text.splitlines():
        if line.startswith("//!"):
            if hdr is None or body and any(l.strip() for l in body):
                if hdr is not None:
                    passes.append((hdr, "\n".join(body)))
                hdr, body = {"BIND": []}, []
            key, _, val = line[3:].partition(" ")
            if key == "BIND":
                hdr["BIND"].append(val.strip())
            elif key in ("DESC", "HOOK", "SAVE", "WIDTH", "HEIGHT", "OFFSET", "COMPUTE", "COMPONENTS", "WHEN"):
                hdr[key] = val.strip()
            else:
                raise ValueError(f"directive //!{key} not handled")
        elif hdr is not None:
            body.append(line)
    if hdr is not None:
        passes.append((hdr, "\n".join(body)))
    return passes


def hook_body(body):
    """The statements inside hook() { ... } (and, for compute passes, the declarations before it)."""
    m = re.search(r"(?:vec4|void)\s+hook\s*\(\s*\)\s*\{", body)
    if not m:
        raise ValueError("no hook()")
    inner = body[m.end():body.rindex("}")]
    return body[:m.start()], inner


def parse(text):
    """Shader text -> list of Nodes (the last one is the 'out' node)."""
    why = []
    if re.search(r"//!(?:HOOK|BIND) (?:NATIVE|MAIN|CHROMA|RGB)\b", text):
        why.append("reads the colour planes (NATIVE/CHROMA), not only luma")
    if "exp(" in text:
        why.append("SiLU activation x / (1 + exp(-x)): needs a third activation code")
    if why:
        raise NotExpressible("; ".join(why))
    nodes, latest = [], {"LUMA@0,0": -1}

    def ref(tex, a=0, b=0):
        key = f"{tex}@{a},{b}"
        if key not in latest:
            raise ValueError(f"texture {key} read before it is written")
        return latest[key]

    for hdr, body in split_passes(text):
        if hdr.get("HOOK") != "LUMA" or any(b in ("NATIVE", "MAIN", "CHROMA", "RGB") for b in hdr["BIND"]):
            raise NotExpressible(f"pass '{hdr.get('DESC')}' hooks {hdr.get('HOOK')} / binds {hdr['BIND']}: not a luma-only network")
        pre, inner = hook_body(body)
        if "fract(" in inner:
            out = parse_out(hdr, inner, ref)
            nodes.append(out)
            continue
        if "texelFetch" in pre + inner:
            new = parse_compute(hdr, pre, inner, ref)
        else:
            new = [parse_fragment(hdr, inner, ref)]
        for node in new:                       # resolve reads first, then publish this pass's outputs
            nodes.append(node)
        for node in new:
            latest[node.name] = len(nodes) - len(new) + new.index(node)
    if not nodes or nodes[-1].kind != "out":
        raise ValueError("no aggregation / depth-to-space pass at the end")
    return nodes


def statements(inner):
    s = re.sub(r"//[^\n]*", "", inner)
    return [re.sub(r"\s+", " ", t).strip() for t in s.split(";") if t.strip()]


def parse_fragment(hdr, inner, ref):
    """A pass that samples through NAME_texOff (the edge pixel repeated): FSRCNN(X), ArtCNN C4F8 and C4F64."""
    name = f"{hdr.get('SAVE', 'LUMA')}@0,0"
    node = Node(name)
    node.pad = EDGE
    binds = set(hdr["BIND"])

    def tex(t):
        if t not in binds:
            raise ValueError(f"{t} used but not bound in '{hdr.get('DESC')}'")
        return ref(t)

    def add_terms(vals, src, dx, dy, cin):
        if cin == 1:                                       # vec4 * scalar: one input channel, four outputs
            for co in range(4):
                node.terms.append((src, 0, co, dy, dx, vals[co]))
        else:                                              # GLSL mat4 is column-major: column j multiplies input component j
            for j in range(4):
                for co in range(4):
                    node.terms.append((src, j, co, dy, dx, vals[4 * j + co]))

    TEX = rf"(\w+)_texOff\((?:{OFF})\)"
    for st in statements(inner):
        if m := re.fullmatch(rf"vec4 (?:res|result) = vec4\(({NL})\)", st):
            v = nums(m.group(1))
            node.bias = np.array(v * 4 if len(v) == 1 else v, float)
        elif m := re.fullmatch(rf"(?:res|result) \+= vec4\(({NL})\) \* (?:float\({TEX}\)|{TEX}\.x)", st):
            v = nums(m.group(1))
            t, i = (m.group(2), 3) if m.group(2) else (m.group(5), 6)
            dx, dy = off(m, i)
            add_terms(v, (tex(t),), dx, dy, 1)
        elif m := re.fullmatch(rf"(?:res|result) \+= mat4(?:x4)?\(({NL})\) \* (?:vec4\({TEX}\)|{TEX})", st):
            v = nums(m.group(1))
            t, i = (m.group(2), 3) if m.group(2) else (m.group(5), 6)
            dx, dy = off(m, i)
            add_terms(v, (tex(t),), dx, dy, 4)
        elif m := re.fullmatch(rf"(?:res|result) \+= mat4(?:x4)?\(({NL})\) \* \({TEX} \+ {TEX}\)", st):
            v = nums(m.group(1))
            a, b = off(m, 3), off(m, 6)
            if a != b:
                raise ValueError(f"sum read at two offsets: {st[:80]}")
            add_terms(v, (tex(m.group(2)), tex(m.group(5))), a[0], a[1], 4)
        elif m := re.fullmatch(rf"res \+= {TEX}", st):
            if off(m, 2) != (0, 0):
                raise ValueError(f"residual read at an offset: {st}")
            node.resid.append(tex(m.group(1)))
        elif m := re.fullmatch(r"res(?:\[(\d)\]|\.([xyzw])) \+= (.*)", st):
            co = int(m.group(1)) if m.group(1) is not None else "xyzw".index(m.group(2))
            rhs = m.group(3).replace(" ", "")
            pat = rf"dot\(vec4\(({NL})\),{TEX}\)"
            found = list(re.finditer(pat, rhs.replace(" ", "")))
            if "+".join(f.group(0) for f in found) != rhs:
                raise ValueError(f"unrecognised sum: {st[:120]}")
            for f in found:
                v = nums(f.group(1))
                dx, dy = off(f, 3)
                for ci in range(4):
                    node.terms.append(((tex(f.group(2)),), ci, co, dy, dx, v[ci]))
        elif m := re.fullmatch(rf"res = max\(res, {ZERO4}\) \+ vec4\(({NL})\) \* min\(res, {ZERO4}\)", st):
            node.act, node.alpha = PRELU, np.array(nums(m.group(1)))
        elif m := re.fullmatch(rf"res = mix\(res, vec4\(({NL})\) \* res, lessThan\(res, {ZERO4}\)\)", st):
            node.act, node.alpha = PRELU, np.array(nums(m.group(1)))
        elif st in ("return res", "return vec4(res)", "return result",
                    "imageStore(out_image, ivec2(gl_GlobalInvocationID), result)"):
            pass
        elif st in ("return max(result, vec4(0.0))", "imageStore(out_image, ivec2(gl_GlobalInvocationID), max(result, vec4(0.0)))"):
            node.act = RELU
        elif m := re.fullmatch(rf"imageStore\(out_image, ivec2\(gl_GlobalInvocationID\), \({TEX} \+ {TEX}\)\)", st):
            if off(m, 2) != (0, 0) or off(m, 5) != (0, 0):
                raise ValueError(f"sum pass at an offset: {st}")
            node.kind, node.sum = "sum", [tex(m.group(1)), tex(m.group(4))]
        else:
            raise ValueError(f"unrecognised statement in '{hdr.get('DESC')}': {st[:160]}")
    if node.kind == "conv" and not node.terms:
        raise ValueError(f"pass '{hdr.get('DESC')}' has no terms")
    return node


def parse_compute(hdr, pre, inner, ref):
    """ArtCNN's compute passes: inputs staged in shared memory with texelFetch, several vec4 groups packed into one texture at
    sub-pixel positions (a, b), one Node per stored group."""
    m = re.search(r"const ivec2 ksize = ivec2\((\d+), (\d+)\)", pre)
    if not m:
        raise ValueError("compute pass without ksize")
    ox, oy = int(m.group(1)) // 2, int(m.group(2)) // 2
    binds = set(hdr["BIND"])
    loads = {}
    fetch = r"(\w+)_mul \* texelFetch\((\w+)_raw, input_base \+ ivec2\((\d+), (\d+)\), 0\)(\.x)?"
    for m in re.finditer(r"inp\[(\d+)\]\[y\]\[x\] = (?:V4|F)\((.*?)\);", inner):
        found = list(re.finditer(fetch, m.group(2)))
        if " + ".join(q.group(0) for q in found) != m.group(2).strip() or \
                any(q.group(1) != q.group(2) or q.group(1) not in binds for q in found):
            raise ValueError(f"unrecognised load: {m.group(0)[:160]}")
        loads[int(m.group(1))] = tuple(ref(q.group(1), int(q.group(3)), int(q.group(4))) for q in found)
    taps = {}
    for m in re.finditer(r"const (?:V4|F) inp_(\d+)_(\d+)_(\d+) = inp\[(\d+)\]\[local_xy\.y \+ (\d+)\]\[local_xy\.x \+ (\d+)\];", inner):
        taps[m.group(0).split()[2]] = (int(m.group(4)), int(m.group(6)) - ox, int(m.group(5)) - oy)
    bias = {int(m.group(1)): nums(m.group(2)) for m in re.finditer(rf"V4 result(\d+) = V4\(({NL})\);", inner)}
    stores = {}
    for m in re.finditer(r"imageStore\(out_image, output_base \+ ivec2\((\d+), (\d+)\), (max\()?result(\d+)(, V4\(0\.0\)\))?\);", inner):
        stores[int(m.group(4))] = (int(m.group(1)), int(m.group(2)), bool(m.group(3)))
    nodes = {r: Node(f"{hdr['SAVE']}@{stores[r][0]},{stores[r][1]}") for r in bias}
    terms = re.findall(rf"result(\d+) \+= (V4|M4)\(({NL})\) \* (inp_\d+_\d+_\d+);", inner)
    accum = len(re.findall(r"result\d+ \+=", inner))
    if len(terms) != accum or len(re.findall(r"inp\[\d+\]\[y\]\[x\] =", inner)) != len(loads):
        raise ValueError(f"'{hdr.get('DESC')}': {accum} accumulations, {len(terms)} understood")
    if set(stores) != set(bias) or inner.count("imageStore") != len(stores):
        raise ValueError(f"'{hdr.get('DESC')}': results {sorted(bias)} stored {sorted(stores)}")
    for r, kind, vals, tap in terms:
        node, v = nodes[int(r)], nums(vals)
        k, dx, dy = taps[tap]
        src = loads[k]
        if kind == "V4":
            for co in range(4):
                node.terms.append((src, 0, co, dy, dx, v[co]))
        else:
            for j in range(4):
                for co in range(4):
                    node.terms.append((src, j, co, dy, dx, v[4 * j + co]))
    out = []
    for r in sorted(nodes):
        node = nodes[r]
        node.bias = np.array(bias[r], float)
        node.act = RELU if stores[r][2] else NONE
        node.pad = ZERO
        out.append(node)
    return out


def parse_out(hdr, inner, ref):
    """The aggregation (FSRCNN/FSRCNNX) or depth-to-space (ArtCNN) pass at twice the size."""
    node = Node("LUMA@0,0", "out")
    if "OFFSET" in hdr:
        node.offset = tuple(float(v) for v in hdr["OFFSET"].split())
    binds = set(hdr["BIND"])
    for st in statements(inner):
        if re.fullmatch(r"vec2 (?:fcoord|f0) = fract\((\w+)_pos \* \1_size\)", st) or \
                re.fullmatch(r"vec2 base = (\w+)_pos \+ \(vec2\(0\.5\) - fcoord\) \* \1_pt", st) or \
                re.fullmatch(r"ivec2 (?:index|i0) = ivec2\((?:fcoord|f0) \* vec2\(2(?:\.0)?\)\)", st) or \
                st == "vec4 result = vec4(0.0, 0.0, 0.0, 1.0)" or \
                st in ("return vec4(res, 0, 0, 1)", "return clamp(result, 0.0, 1.0)",
                       "imageStore(out_image, ivec2(gl_GlobalInvocationID), clamp(result, 0.0, 1.0))"):
            continue
        if m := re.fullmatch(rf"float res = ({NUM})", st):
            node.scalar = float(m.group(1))
        elif m := re.fullmatch(r"res \+= \(((?:\w+_tex\(base\)\+?)+)\)\[index\.y \* 2 \+ index\.x\]", st):
            node.sum += [ref(t) for t in re.findall(r"(\w+)_tex\(base\)", m.group(1)) if t in binds]
            node.order = "yx"
        elif m := re.fullmatch(r"vec4 res = (\w+)_tex\(base\)", st):
            node.sum.append(ref(m.group(1)))
        elif st == "return vec4(res[index.x * 2 + index.y], 0, 0, 1)":
            node.order = "xy"
        elif m := re.fullmatch(r"result\.x = (\w+)_tex\(\(vec2\(0\.5\) - f0\) \* \1_pt \+ \1_pos\)\[i0\.y \* 2 \+ i0\.x\]", st):
            node.sum.append(ref(m.group(1)))
            node.order = "yx"
        else:
            raise ValueError(f"unrecognised statement in the aggregation: {st[:160]}")
    if not node.sum:
        raise ValueError("aggregation reads nothing")
    return node


# ----------------------------------------------------------------------------------------------------------------- lowering

def lower(nodes):
    """Nodes -> (ops, out_op)."""
    final = nodes[-1]
    uses = {}
    for n in nodes:
        for s in [s for t in n.terms for s in t[0]] + n.resid + n.sum:
            uses[s] = uses.get(s, 0) + 1

    folded, last_terms, last_pad = set(), [], set()
    last_bias = np.full(4, final.scalar)

    def fold(i):
        nonlocal last_bias
        n = nodes[i]
        if uses.get(i) != 1:
            raise ValueError(f"{n.name} feeds the output and something else")
        if n.kind == "sum":
            for s in n.sum:
                fold(s)
        elif n.kind == "conv" and n.act == NONE and not n.resid:
            last_terms.extend(n.terms)
            last_bias = last_bias + n.bias
            last_pad.add(n.pad)
        else:
            raise ValueError(f"{n.name} feeds the output but is not linear")
        folded.add(i)

    for s in final.sum:
        fold(s)
    if len(last_pad) != 1:
        raise ValueError("last layer reads with two pad modes")

    ops, chans, loc, adds = [], {0: 1}, {-1: (0, 0)}, {}

    def emit(op):
        ops.append(op)
        t = len(ops)
        chans[t] = op["w"].shape[3] if op["type"] == CONV else chans[op["a"]]
        return t

    def source(src):
        """A read of node ids summed -> (tensor-level key, channel offset)."""
        ls = [loc[s] for s in src]
        if any(l[1] != ls[0][1] for l in ls):
            raise ValueError("a summed read at different channel offsets")
        return tuple(l[0] for l in ls), ls[0][1]

    def tensor(key):
        if len(key) == 1:
            return key[0]
        if len(key) != 2 or chans[key[0]] != chans[key[1]]:
            raise ValueError(f"cannot add tensors {key}")
        if key not in adds:
            adds[key] = emit({"type": ADD, "a": key[0], "b": key[1]})
        return adds[key]

    def weights(terms, cout_groups):
        keys = {source(t[0])[0] for t in terms}
        if len(keys) != 1:
            raise ValueError(f"a layer reads {len(keys)} different tensors")
        src = tensor(keys.pop())
        r = max(max(abs(t[3]), abs(t[4])) for t in terms)
        w = np.zeros((2 * r + 1, 2 * r + 1, chans[src], 4 * cout_groups))
        return src, r, w

    def flush(group):
        if not group:
            return
        terms = [t for i in group for t in nodes[i].terms]
        src, r, w = weights(terms, len(group))
        for j, i in enumerate(group):
            for s, ci, co, dy, dx, v in nodes[i].terms:
                w[dy + r, dx + r, source(s)[1] + ci, 4 * j + co] += v
        n0 = nodes[group[0]]
        bias = np.concatenate([nodes[i].bias for i in group])
        alpha = np.concatenate([nodes[i].alpha for i in group]) if n0.act == PRELU else None
        if n0.resid:
            rk = {source((nodes[i].resid[0],)) for i in group}
            rt = {k[0] for k, _ in rk}
            if any(len(nodes[i].resid) != 1 for i in group) or len(rt) != 1 or \
                    [source((nodes[i].resid[0],))[1] for i in group] != [4 * j for j in range(len(group))]:
                raise ValueError("residual textures do not line up with the layer's channels")
            res = tensor((rt.pop(),))
            t = emit({"type": CONV, "src": src, "w": w, "bias": bias, "act": NONE, "pad": n0.pad, "alpha": None})
            t = emit({"type": ADD, "a": t, "b": res})
            if n0.act != NONE:
                eye = np.eye(4 * len(group)).reshape(1, 1, 4 * len(group), 4 * len(group))
                t = emit({"type": CONV, "src": t, "w": eye, "bias": np.zeros(4 * len(group)), "act": n0.act, "pad": ZERO,
                          "alpha": alpha})
        else:
            t = emit({"type": CONV, "src": src, "w": w, "bias": bias, "act": n0.act, "pad": n0.pad, "alpha": alpha})
        for j, i in enumerate(group):
            loc[i] = (t, 4 * j)

    def signature(n):
        return (frozenset(source(t[0])[0] for t in n.terms), n.act, n.pad,
                frozenset(source((s,))[0] for s in n.resid))

    group, sig = [], None
    for i, n in enumerate(nodes[:-1]):
        if i in folded:
            continue
        if n.kind != "conv":
            raise ValueError(f"{n.name}: a sum pass that does not feed the output")
        reads = [s for t in n.terms for s in t[0]] + n.resid
        if any(s not in loc for s in reads):
            flush(group)
            group, sig = [], None
        s = signature(n)
        if group and s != sig:
            flush(group)
            group = []
        group.append(i)
        sig = s
    flush(group)

    # the last conv: folded partial sums, interleave order, offset
    src, r, w = weights(last_terms, 1)
    for s, ci, co, dy, dx, v in last_terms:
        w[dy + r, dx + r, source(s)[1] + ci, co] += v
    bias = last_bias.copy()
    if final.order == "xy":                         # their channel 2c + r -> ours 2r + c
        w, bias = w[..., [0, 2, 1, 3]], bias[[0, 2, 1, 3]]
    w, bias = shift(w, bias, final.offset)
    out = emit({"type": CONV, "src": src, "w": w, "bias": bias, "act": NONE, "pad": last_pad.pop(), "alpha": None})
    return ops, out - 1


SHIFT_SIGN = +1      # libplacebo shows the image at texture position u + SHIFT_SIGN * offset (custom_mpv.c: rect x0 += offset)


def shift(w, bias, offset):
    """The doubled picture libplacebo shows is the shader's output moved by `offset` pixels: T(p) = S(p + SHIFT_SIGN * offset).
    Re-index the last conv so that channel 2r + c is T itself: T(2y + r) = S(2(y + q) + rr)."""
    ox, oy = offset
    if ox == 0 and oy == 0:
        return w, bias
    if ox != int(ox) or oy != int(oy):
        raise NotExpressible(f"OFFSET {offset} is not a whole pixel")
    k = w.shape[0]
    r = k // 2
    plan = []
    for ch in range(4):
        rr, cc = ch // 2, ch % 2
        my, mx = rr + SHIFT_SIGN * int(oy), cc + SHIFT_SIGN * int(ox)
        plan.append((ch, (my % 2) * 2 + mx % 2, my // 2, mx // 2))
    grow = max(max(abs(q[2]), abs(q[3])) for q in plan)
    out = np.zeros((k + 2 * grow, k + 2 * grow) + w.shape[2:])
    for ch, src_ch, qy, qx in plan:
        out[grow + qy:grow + qy + k, grow + qx:grow + qx + k, :, ch] = w[..., src_ch]
    return out, np.array([bias[p[1]] for p in plan])


# ----------------------------------------------------------------------------------------------------------------- ONNX

def _varint(b, i):
    v = s = 0
    while True:
        c = b[i]
        i += 1
        v |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return v, i


def _fields(b):
    """Protobuf wire format: (field number, wire type, value) for every field of one message."""
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        f, t = key >> 3, key & 7
        if t == 0:
            v, i = _varint(b, i)
        elif t == 1:
            v, i = b[i:i + 8], i + 8
        elif t == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif t == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError(f"protobuf wire type {t}")
        yield f, t, v


def _ints(t, v):
    """A repeated int64 field: packed (wire type 2) or one varint; two's complement for negatives."""
    vals = []
    if t == 2:
        i = 0
        while i < len(v):
            x, i = _varint(v, i)
            vals.append(x)
    else:
        vals.append(v)
    return [x - (1 << 64) if x >= 1 << 63 else x for x in vals]


def _tensor(b):
    dims, dtype, name, raw, floats, ints = [], 1, "", None, [], []
    for f, t, v in _fields(b):
        if f == 1:
            dims += _ints(t, v)
        elif f == 2:
            dtype = v
        elif f == 4:
            floats += list(np.frombuffer(v, "<f4")) if t == 2 else [struct.unpack("<f", v)[0]]
        elif f in (5, 7):
            ints += _ints(t, v)
        elif f == 8:
            name = v.decode()
        elif f == 9:
            raw = v
        elif f == 14 and v == 1:
            raise NotExpressible(f"tensor {name or '?'} is stored outside the .onnx file")
    if raw is not None:
        kinds = {1: "<f4", 6: "<i4", 7: "<i8", 10: "<f2", 11: "<f8"}
        if dtype not in kinds:
            raise NotExpressible(f"tensor {name} has ONNX data type {dtype}")
        a = np.frombuffer(raw, kinds[dtype])
    else:
        a = np.array(floats if dtype in (1, 10, 11) else ints)
    a = a.astype(np.float32) if dtype in (1, 10, 11) else a.astype(np.int64)
    return name, a.reshape(dims) if dims else a.reshape(())


def read_onnx(path):
    """-> nodes [{op, inputs, outputs, attrs}], constants {name: array}, graph input names, graph output names."""
    graph = next(v for f, t, v in _fields(Path(path).read_bytes()) if f == 7)
    nodes, consts, inputs, outputs = [], {}, [], []
    for f, t, v in _fields(graph):
        if f == 1:
            node = {"op": "", "inputs": [], "outputs": [], "attrs": {}}
            for nf, nt, nv in _fields(v):
                if nf == 1:
                    node["inputs"].append(nv.decode())
                elif nf == 2:
                    node["outputs"].append(nv.decode())
                elif nf == 4:
                    node["op"] = nv.decode()
                elif nf == 7 and nv:
                    raise NotExpressible(f"operator domain {nv.decode()}")
                elif nf == 5:
                    name, val = "", None
                    for af, at, av in _fields(nv):
                        if af == 1:
                            name = av.decode()
                        elif af == 2:
                            val = struct.unpack("<f", av)[0]
                        elif af == 3:
                            val = _ints(0, av)[0]
                        elif af == 4:
                            val = av.decode()
                        elif af == 5:
                            val = _tensor(av)[1]
                        elif af == 8:
                            val = (val or []) + _ints(at, av)
                    node["attrs"][name] = val
            if node["op"] == "Constant":
                consts[node["outputs"][0]] = np.asarray(node["attrs"]["value"])
            else:
                nodes.append(node)
        elif f == 5:
            name, a = _tensor(v)
            consts[name] = a
        elif f in (11, 12):
            name = next(x.decode() for xf, xt, x in _fields(v) if xf == 1)
            (inputs if f == 11 else outputs).append(name)
    return nodes, consts, [n for n in inputs if n not in consts], outputs


LAYOUT_OPS = ("Reshape", "Squeeze", "Unsqueeze", "Transpose")


def export_onnx(path, out=None):
    """An ONNX model of Conv / Relu / Add / DepthToSpace (and a 0..1 clip, and layout ops on the 1-channel ends) -> ops."""
    nodes, consts, inputs, outputs = read_onnx(path)
    kinds = {n["op"] for n in nodes}
    allowed = {"Conv", "Relu", "Add", "DepthToSpace", "Clip", "Min", "Max"} | set(LAYOUT_OPS)
    reasons = []
    if "Sigmoid" in kinds and "Mul" in kinds:
        reasons.append("SiLU activations (x * sigmoid(x))")
    if kinds - allowed - ({"Sigmoid", "Mul"} if reasons else set()):
        reasons.append("operators " + ", ".join(sorted(kinds - allowed - {"Sigmoid", "Mul"})))
    if len(inputs) != 1:
        reasons.append(f"{len(inputs)} graph inputs")
    if reasons:
        raise NotExpressible("; ".join(reasons))
    uses = {}
    for n in nodes:
        for x in n["inputs"]:
            uses[x] = uses.get(x, 0) + 1
    ops = []
    tens = {inputs[0]: (0, 1)}      # ONNX name -> (tensor index, channels)
    pic = set()                     # names that hold the doubled picture (after DepthToSpace)
    out_op = None

    def scalar(name, want):
        v = consts.get(name)
        if v is None or v.size != 1 or float(v.reshape(-1)[0]) != want:
            raise NotExpressible(f"a clip bound other than {want}")

    for n in nodes:
        op, ins, o = n["op"], n["inputs"], n["outputs"][0]
        at = n["attrs"]
        if op in LAYOUT_OPS:
            if ins[0] in pic:
                pic.add(o)
            elif ins[0] in tens and tens[ins[0]][1] == 1:
                tens[o] = tens[ins[0]]
            else:
                raise NotExpressible(f"{op} on a multi-channel tensor")
        elif op in ("Clip", "Min", "Max"):
            if ins[0] not in pic:
                raise NotExpressible(f"{op} inside the network")
            if op == "Clip":
                lo = at.get("min", None)
                hi = at.get("max", None)
                if len(ins) > 1 and ins[1]:
                    scalar(ins[1], 0.0)
                elif lo is not None and lo != 0.0:
                    raise NotExpressible("a clip bound other than 0")
                if len(ins) > 2 and ins[2]:
                    scalar(ins[2], 1.0)
                elif hi is not None and hi != 1.0:
                    raise NotExpressible("a clip bound other than 1")
            else:
                scalar(ins[1], 1.0 if op == "Min" else 0.0)
            pic.add(o)
        elif op == "Conv":
            src, cin = tens[ins[0]]
            w = consts[ins[1]]
            cout, wcin, kh, kw = w.shape
            k = kh
            if (wcin != cin or kh != kw or k % 2 == 0 or at.get("group", 1) != 1
                    or any(s != 1 for s in at.get("strides", [1, 1])) or any(d != 1 for d in at.get("dilations", [1, 1]))):
                raise NotExpressible(f"a Conv that is not a plain odd square stride-1 convolution ({w.shape})")
            auto = at.get("auto_pad", "NOTSET")
            pads = at.get("pads", [0, 0, 0, 0])
            if not (auto in ("SAME_UPPER", "SAME_LOWER") or (auto == "NOTSET" and list(pads) == [k // 2] * 4)
                    or (auto == "VALID" and k == 1)):
                raise NotExpressible(f"Conv padding {auto} {pads}")
            bias = consts[ins[2]].reshape(-1) if len(ins) > 2 and ins[2] else np.zeros(cout, np.float32)
            ops.append({"type": CONV, "src": src, "w": w.transpose(2, 3, 1, 0).astype(np.float32), "bias": bias.astype(np.float32),
                        "act": NONE, "pad": ZERO})
            tens[o] = (len(ops), cout)
        elif op == "Relu":
            t, c = tens[ins[0]]
            if t > 0 and ops[t - 1]["type"] == CONV and ops[t - 1]["act"] == NONE and uses.get(ins[0], 0) == 1:
                ops[t - 1]["act"] = RELU
                tens[o] = (t, c)
            else:
                ops.append({"type": CONV, "src": t, "w": np.eye(c, dtype=np.float32).reshape(1, 1, c, c),
                            "bias": np.zeros(c, np.float32), "act": RELU, "pad": ZERO})
                tens[o] = (len(ops), c)
        elif op == "Add":
            (a, ca), (b, cb) = tens[ins[0]], tens[ins[1]]
            if ca != cb:
                raise NotExpressible("Add of tensors with different channel counts")
            ops.append({"type": ADD, "a": a, "b": b})
            tens[o] = (len(ops), ca)
        elif op == "DepthToSpace":
            t, c = tens[ins[0]]
            if at.get("blocksize") != 2 or c != 4 or t == 0 or out_op is not None:
                raise NotExpressible(f"DepthToSpace of {c} channels, block {at.get('blocksize')}")
            out_op = t - 1
            pic.add(o)
    if out_op is None or any(x not in pic for x in outputs):
        raise NotExpressible("the graph output is not the DepthToSpace picture")
    if out:
        write_cnn(out, ops, out_op)
    return ops, out_op


def export(path, out=None):
    """A shader (.glsl/.hook) or an ONNX model (.onnx) -> (ops, out_op); written to out as CNN1 if given."""
    if Path(path).suffix.lower() == ".onnx":
        return export_onnx(path, out)
    nodes = parse(Path(path).read_text(encoding="utf-8"))
    ops, out_op = lower(nodes)
    if out:
        write_cnn(out, ops, out_op)
    return ops, out_op


def family(stem):
    return next(f for f in ("FSRCNNX", "FSRCNN", "ArtCNN") if stem.startswith(f))


# ----------------------------------------------------------------------------------------------------------------- check

PRE = ("scale=out_color_matrix=bt709:out_range=pc,format=yuv444p16le,"
       "setparams=colorspace=bt709:range=pc:color_primaries=bt709:color_trc=iec61966-2-1")
TAGS = "setparams=colorspace=bt709:range=pc:color_primaries=bt709:color_trc=iec61966-2-1"


def ffmpeg(exe, args, cwd=None):
    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y"] + args, check=True, cwd=cwd)


def placebo(exe, raw, w, h, out, fmt="yuv444p16le", shader=None, scale=2, src_ppm=None):
    """libplacebo on a yuv444p16le raw frame (or, src_ppm: on the PPM picture as swscale converts it) at scale times
    its size; returns the output planes as float64 0..1 [planes, H, W] (yuv444p16le) or [H, W, 3] (rgb48le)."""
    pl = (f"libplacebo=w={w * scale}:h={h * scale}:format={fmt}:dithering=none:upscaler=spline36:downscaler=mitchell:"
          f"sigmoid=0:disable_linear=1")
    cwd = None
    if shader:          # ffmpeg runs in the shader's folder so the filter sees a bare name
        cwd = Path(shader).resolve().parent
        pl += ":custom_shader_path=" + Path(shader).name
    if src_ppm:
        inp = ["-i", str(Path(src_ppm).resolve())]
        vf = f"{PRE},{pl}"
    else:
        inp = ["-f", "rawvideo", "-pix_fmt", "yuv444p16le", "-s", f"{w}x{h}", "-i", str(Path(raw).resolve())]
        vf = f"{TAGS},{pl}"
    ffmpeg(exe, ["-init_hw_device", "vulkan"] + inp + ["-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", fmt,
                                                        str(Path(out).resolve())], cwd=cwd)
    a = np.fromfile(out, "<u2").astype(np.float64) / 65535
    return a.reshape(3, h * scale, w * scale) if fmt == "yuv444p16le" else a.reshape(h * scale, w * scale, 3)


def score(lp, ref, band=14):
    """lp, ref [2H, 2W]. PSNR and max error over all, the interior, the border band (band doubled-picture pixels) and per
    sub-pixel phase in the interior."""
    d = lp - ref
    inner = np.zeros(d.shape, bool)
    inner[band:-band, band:-band] = True

    def psnr(x):
        m = float(np.mean(x * x))
        return 99.0 if m == 0 else 10 * np.log10(1 / m)
    phase = [float(np.abs(d[r::2, c::2][inner[r::2, c::2]]).max()) for r in (0, 1) for c in (0, 1)]
    return {"psnr": psnr(d), "max": float(np.abs(d).max()), "psnr_in": psnr(d[inner]), "max_in": float(np.abs(d[inner]).max()),
            "psnr_band": psnr(d[~inner]), "max_band": float(np.abs(d[~inner]).max()),
            "max_not_r0c0": float(np.abs(d[1:, 1:]).max()), "phase": phase}


def load_module(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lsb(x):
    return f"{x * 255:.3f}"


def check(a):
    """Errors are printed in 8-bit steps (1/255). Per frame: a no-shader 1x control (libplacebo's own floor), then per net the
    numpy forward of the .cnn against libplacebo running the original shader at exactly 2x on the frame's own Y plane with
    neutral chroma (U = V = 32768), output as yuv444p16le, compared on Y. On the first frame also: the other pad mode (border
    band), the forward with float16 pass textures cut toward zero (libplacebo's storage here), the frame's real chroma (Y out),
    and the PPM route (the picture through swscale, rgb48 out, Y = 0.2126 R + 0.7152 G + 0.0722 B). Nets exported from ONNX
    have no shader for libplacebo; every .onnx that has a .glsl of the same stem is exported both ways and the two compared
    (that proves the ONNX reading: weight layout, ReLU placement, the skip add, DepthToSpace order, padding)."""
    a.work.mkdir(parents=True, exist_ok=True)
    manifest = a.cnn / "nets.txt"
    if manifest.exists():
        nets = [a.cnn / line.split("\t")[0] for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    else:
        nets = sorted(a.cnn.glob("*.cnn"))
    if a.only:
        nets = [n for n in nets if n.stem in a.only]
    for onnx in sorted(a.nets.glob("*.onnx")):
        glsl = onnx.with_suffix(".glsl")
        if not glsl.exists():
            continue
        (o_ops, o_out), (g_ops, g_out) = export(onnx), export(glsl)
        same = len(o_ops) == len(g_ops) and o_out == g_out and all(
            p["type"] == q["type"] and (p["type"] == ADD and (p["a"], p["b"]) in ((q["a"], q["b"]), (q["b"], q["a"]))
                                        or p["type"] == CONV and p["w"].shape == q["w"].shape and p["act"] == q["act"]
                                        and p["pad"] == q["pad"] and p["src"] == q["src"])
            for p, q in zip(o_ops, g_ops))
        line = f"{onnx.name} against {glsl.name}: graph {'the same' if same else 'DIFFERENT'}"
        if same:
            dw = max(float(np.abs(p["w"] - q["w"]).max()) for p, q in zip(o_ops, g_ops) if p["type"] == CONV)
            db = max(float(np.abs(p["bias"] - q["bias"]).max()) for p, q in zip(o_ops, g_ops) if p["type"] == CONV)
            line += f", weights max |difference| {dw:.2e}, biases {db:.2e}"
        h, w = load_ppm_size(a.frames[0])
        y = ((np.asarray(read_ppm(a.frames[0]), np.float64) / 255) @ K709.astype(np.float64)).astype(np.float32)
        s = score(picture(forward(o_ops, o_out, y)).astype(np.float64), picture(forward(g_ops, g_out, y)).astype(np.float64))
        print(f"{line}; forward on {a.frames[0].name}: {s['psnr']:.1f} dB, max {lsb(s['max'])} (band {lsb(s['max_band'])})",
              flush=True)
    rows = []
    k709 = K709.astype(np.float64)
    for fi, frame in enumerate(a.frames):
        h, w = load_ppm_size(frame)
        tag = f"{frame.parent.parent.name}_{frame.stem}"
        yuv = a.work / f"{tag}.yuv"
        ffmpeg(a.ffmpeg, ["-i", str(frame.resolve()), "-vf", PRE, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "yuv444p16le",
                          str(yuv.resolve())])
        planes = np.fromfile(yuv, "<u2").reshape(3, h, w)
        y = (planes[0].astype(np.float64) / 65535).astype(np.float32)
        neutral = a.work / f"{tag}_neutral.yuv"
        np.concatenate([planes[0].ravel(), np.full(2 * h * w, 32768, np.uint16)]).astype("<u2").tofile(neutral)
        exact = (np.asarray(read_ppm(frame), np.float64) / 255) @ k709
        print(f"{frame} {w}x{h}: swscale's Y plane against 0.2126 R + 0.7152 G + 0.0722 B of the PPM: max "
              f"{lsb(np.abs(planes[0] / 65535 - exact).max())}", flush=True)
        ctl = placebo(a.ffmpeg, neutral, w, h, a.work / "ctl.raw", scale=1)[0]
        c = score(ctl, planes[0] / 65535)
        print(f"  control, no shader at 1x: {c['psnr']:.1f} dB, max {lsb(c['max'])}, mean {lsb(float(np.mean(ctl - planes[0] / 65535)))}",
              flush=True)
        for net in nets:
            glsl = a.nets / (net.stem + ".glsl")
            if not glsl.exists():
                print(f"  {net.stem:34s} no shader (exported from ONNX): no libplacebo comparison", flush=True)
                continue
            ops, out_op = read_cnn(net)
            ref = picture(forward(ops, out_op, y))
            lp = placebo(a.ffmpeg, neutral, w, h, a.work / "lp.raw", shader=glsl)[0]
            s = score(lp, ref)
            row = {"frame": tag, "net": net.stem, **s}
            line = (f"  {net.stem:34s} {s['psnr']:5.1f} dB max {lsb(s['max'])} | inside {s['psnr_in']:5.1f} max {lsb(s['max_in'])}"
                    f" | band {s['psnr_band']:5.1f} max {lsb(s['max_band'])} (without row 0 / column 0: max {lsb(s['max_not_r0c0'])})"
                    f" | phases {' '.join(lsb(p) for p in s['phase'])}")
            if fi == 0:
                alt = score(lp, picture(forward(ops, out_op, y, flip_pad=True)))
                hf = score(lp, half16(picture(forward(ops, out_op, y, half=True))).astype(np.float64))
                rr = score(placebo(a.ffmpeg, yuv, w, h, a.work / "lp_real.raw", shader=glsl)[0], ref)
                rgbo = placebo(a.ffmpeg, None, w, h, a.work / "lp_rgb.raw", fmt="rgb48le", shader=glsl, src_ppm=frame)
                ro = score(rgbo @ k709, ref)
                row.update({"alt_psnr_band": alt["psnr_band"], "alt_max_band": alt["max_band"], "half_psnr": hf["psnr"],
                            "half_max": hf["max"], "real_psnr": rr["psnr"], "real_max": rr["max"], "rgb_psnr": ro["psnr"],
                            "rgb_max": ro["max"], "rgb_at_limit": float(np.mean(np.any((rgbo <= 0) | (rgbo >= 1), axis=2)))})
                line += (f"\n  {'':34s} other pad: band {alt['psnr_band']:5.1f} dB max {lsb(alt['max_band'])}"
                         f" | float16 textures: {hf['psnr']:5.1f} dB max {lsb(hf['max'])}"
                         f" | real chroma: {rr['psnr']:5.1f} dB max {lsb(rr['max'])}"
                         f" | rgb48: {ro['psnr']:5.1f} dB max {lsb(ro['max'])} ({100 * row['rgb_at_limit']:.2f} % px at 0 or 1)")
            rows.append(row)
            print(line, flush=True)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(a.work / ("check_only.tsv" if a.only else "check.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(keys) + "\n")
        for r in rows:
            f.write("\t".join(str(r.get(k, "")) for k in keys) + "\n")
    if a.artcnn_int8:
        mod = load_module(a.artcnn_int8)
        layers = mod.parse((a.nets / "ArtCNN_C4F16.glsl").read_text(encoding="utf-8"))
        h, w = load_ppm_size(a.frames[0])
        rgb = np.asarray(read_ppm(a.frames[0]), np.float32) / 255
        y, _, _ = mod.ycbcr(rgb)
        theirs, _ = mod.forward(layers, y)
        ops, out_op = read_cnn(a.cnn / "ArtCNN_C4F16.cnn")
        ours = picture(forward(ops, out_op, y))
        s = score(ours.astype(np.float64), np.clip(theirs, 0, 1).astype(np.float64))
        print(f"ArtCNN C4F16 .cnn against artcnn_int8.py's floating-point forward ({a.frames[0].name}): max {s['max']:.2e} "
              f"(inside {s['max_in']:.2e}, border band {s['max_band']:.2e}), PSNR {s['psnr']:.1f} dB", flush=True)
    if a.rgba:
        w, h = (int(v) for v in a.size.split("x"))
        px = np.fromfile(a.rgba, np.uint8).reshape(h, w, 4)[..., :3].astype(np.float32) / 255
        y = (px @ K709).astype(np.float32)
        a.refs.mkdir(parents=True, exist_ok=True)
        stem = a.rgba.stem.removesuffix("_in")
        for net in nets:
            ops, out_op = read_cnn(net)
            out = picture(forward(ops, out_op, y))
            out.astype("<f4").tofile(a.refs / f"{net.stem}_{stem}.f32")
        print(f"wrote {len(nets)} reference answers to {a.refs}", flush=True)


def read_ppm(p):
    b = Path(p).read_bytes()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", b)
    w, h, mx = (int(v) for v in m.groups())
    if mx != 255:
        raise ValueError("16-bit PPM")
    return np.frombuffer(b, np.uint8, w * h * 3, m.end()).reshape(h, w, 3)


def load_ppm_size(p):
    m = re.match(rb"P6\s+(\d+)\s+(\d+)", Path(p).read_bytes()[:32])
    return int(m.group(2)), int(m.group(1))


# ----------------------------------------------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("glsl", type=Path, help="a shader (.glsl) or an ONNX model (.onnx)")
    e.add_argument("out", type=Path)
    al = sub.add_parser("all")
    al.add_argument("nets", type=Path)
    al.add_argument("out", type=Path)
    c = sub.add_parser("check")
    c.add_argument("nets", type=Path, help="folder with the .glsl shaders and .onnx models")
    c.add_argument("cnn", type=Path, help="folder with the .cnn files")
    c.add_argument("--only", nargs="+", help="these .cnn stems only (results to check_only.tsv instead of check.tsv)")
    c.add_argument("--frames", type=Path, nargs="+", required=True, help="lab dump pictures (<scene>_<t>_in.ppm)")
    c.add_argument("--work", type=Path, default=Path("cnn_check"))
    c.add_argument("--ffmpeg", default="C:/tools/ffmpeg")
    c.add_argument("--artcnn-int8", type=Path, help="artcnn_int8.py: compare ArtCNN C4F16's export with its floating-point forward")
    c.add_argument("--rgba", type=Path, help="RGBA8 input for the GPU runner's reference answers")
    c.add_argument("--size", default="1280x720")
    c.add_argument("--refs", type=Path, help="where <cnn stem>_<input stem>.f32 go (float32 [2H, 2W], clipped)")
    a = ap.parse_args()
    if a.cmd == "export":
        ops, out_op = export(a.glsl, a.out)
        print(f"{a.out}: {len(ops)} ops, {macs(ops)} multiply-adds per input pixel")
    elif a.cmd == "all":
        a.out.mkdir(parents=True, exist_ok=True)
        done, seen = [], {}
        for g in sorted(list(a.nets.glob("*.glsl")) + list(a.nets.glob("*.onnx")), key=lambda p: p.name):
            if g.suffix == ".onnx" and g.with_suffix(".glsl").exists():
                print(f"skip {g.name}: {g.stem}.glsl is exported (check compares the two)")
                continue
            digest = hashlib.sha256(g.read_bytes()).hexdigest()
            if digest in seen:
                print(f"skip {g.name}: the same bytes as {seen[digest]}")
                continue
            seen[digest] = g.name
            try:
                ops, _ = export(g, a.out / (g.stem + ".cnn"))
            except NotExpressible as ex:
                print(f"skip {g.name}: {ex}")
                continue
            fam = family(g.stem)
            done.append((FAMILIES.index(fam), macs(ops), g.stem, fam))
            print(f"{g.stem}.cnn: {len(ops)} ops, {macs(ops)} multiply-adds per input pixel")
        with open(a.out / "nets.txt", "w", encoding="utf-8", newline="\n") as f:
            for _, cost, stem, fam in sorted(done):
                f.write(f"{stem}.cnn\t{NAMES.get(stem, stem.replace('_', ' '))}\t{fam}\t{cost}\n")
        print(f"{len(done)} nets, manifest {a.out / 'nets.txt'}")
    else:
        check(a)


if __name__ == "__main__":
    main()
