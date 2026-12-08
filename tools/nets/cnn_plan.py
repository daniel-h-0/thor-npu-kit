# SPDX-License-Identifier: GPL-3.0-or-later
"""Single-picture networks (.cnn files from cnn_export.py) as plans for an NPU model runner's plan mode (the lab's, not part of
this kit), to time their shapes on the Thor's NPU with dense test weights. Only the shape is carried, never a weight.
  cnn_plan.py <cnn folder> <out folder> [--only STEM ...]
For each distinct shape (a family's variants, DN/DS/enhance/distort, share one), out/<stem>.txt is the plan as the NPU runs it, and
for a shape with PReLU also out/<stem>_relu.txt, the same without the PReLU nodes (what PReLU itself costs). out/nets.tsv lists
stem, the variants it stands for, the largest width, the kernels, PReLU nodes and multiply-adds per input pixel (the 4-channel input
as timed: brightness and three zero channels, as ArtCNN C4F16 was measured on 2026-12-05).
How a .cnn op becomes plan ops:
- conv k, act none / ReLU / Hardtanh(0, 1) -> conv (ReLU is the result's encoding floor on the HTP, and Hardtanh(0, 1) its
  encoding of exactly 0..1: no node); act PReLU -> conv, then prelu.
- add -> add.
- cnn_export.py's carrier of a PReLU after an add (a 1x1 identity convolution with zero bias) -> prelu on the add's result.
- The first convolution reads in8, 4 channels. Edge-repeat padding (FSRCNN's pad 1) is timed as zero padding: the cost is the same
  shape; a deployment would pad or accept a different border.
Run with py -3 -I -X utf8 (the .cnn files come from downloaded shaders; only their op headers and weights are read here).
"""
import argparse
import struct
import sys
from pathlib import Path

import numpy as np

CONV, ADD = 1, 2
NONE, RELU, PRELU, HTANH = 0, 1, 2, 3
IN_CHANNELS = 4


def read_cnn(path):
    b = path.read_bytes()
    if b[:4] != b"CNN1":
        raise ValueError(f"{path.name}: not a CNN1 file")
    n, out = struct.unpack_from("<II", b, 4)
    o, ops = 12, []
    for _ in range(n):
        t, = struct.unpack_from("<I", b, o)
        o += 4
        if t == CONV:
            src, k, cin, cout, act, pad = struct.unpack_from("<6I", b, o)
            o += 24
            w = np.frombuffer(b, np.float32, k * k * cin * cout, o).reshape(k, k, cin, cout)
            o += 4 * k * k * cin * cout
            bias = np.frombuffer(b, np.float32, cout, o)
            alpha = np.frombuffer(b, np.float32, cout, o + 4 * cout) if act == PRELU else None
            o += 4 * cout + (4 * cout if act == PRELU else 0)
            ops.append(dict(type=CONV, src=src, k=k, cin=cin, cout=cout, act=act, pad=pad, w=w, bias=bias, alpha=alpha))
        elif t == ADD:
            a, c = struct.unpack_from("<II", b, o)
            o += 8
            ops.append(dict(type=ADD, a=a, b=c))
        else:
            raise ValueError(f"{path.name}: op type {t}")
    if o != len(b):
        raise ValueError(f"{path.name}: {len(b) - o} bytes left over")
    return ops, out


def identity(op):
    return (op["type"] == CONV and op["k"] == 1 and op["cin"] == op["cout"] and not np.any(op["bias"])
            and np.array_equal(op["w"][0, 0], np.eye(op["cin"], dtype=np.float32)))


def plan(ops, out, relu_only=False):
    """Plan lines, multiply-adds per input pixel, kernels, PReLU count, widest tensor."""
    name = {0: "in8"}                    # .cnn tensor index -> the plan's tensor
    lines, macs, kernels, prelus, wide = [], 0, set(), 0, 0
    for i, op in enumerate(ops):
        t = i + 1
        if op["type"] == ADD:
            lines.append(f"add a{t} {name[op['a']]} {name[op['b']]}")
            name[t] = f"a{t}"
            continue
        src = name[op["src"]]
        if identity(op) and op["act"] in (NONE, PRELU):
            if op["act"] == PRELU and not relu_only:
                lines.append(f"prelu p{t} {src}")
                name[t], prelus = f"p{t}", prelus + 1
            else:
                name[t] = src           # an identity without its PReLU is nothing
            continue
        cin = IN_CHANNELS if op["src"] == 0 else op["cin"]
        lines.append(f"conv c{t} {src} {op['k']} 1 {op['cout']}")
        macs += op["k"] * op["k"] * cin * op["cout"]
        kernels.add(op["k"])
        wide = max(wide, op["cout"])
        name[t] = f"c{t}"
        if op["act"] == PRELU and not relu_only:
            lines.append(f"prelu p{t} c{t}")
            name[t], prelus = f"p{t}", prelus + 1
    lines.append(f"out {name[out + 1]}")
    return lines, macs, sorted(kernels), prelus, wide


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cnn", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    shapes = {}                          # plan text -> [stems]
    info = {}
    for f in sorted(a.cnn.glob("*.cnn")):
        if a.only and f.stem not in a.only:
            continue
        ops, out = read_cnn(f)
        lines, macs, kernels, prelus, wide = plan(ops, out)
        key = "\n".join(lines)
        shapes.setdefault(key, []).append(f.stem)
        info[key] = (ops, out, macs, kernels, prelus, wide)
    rows = ["stem\tvariants\twidest\tkernels\tprelu\tmacs_per_pixel"]
    for key, stems in shapes.items():
        ops, out, macs, kernels, prelus, wide = info[key]
        stem = min(stems, key=len)
        head = f"# {stem} ({', '.join(stems)}) for an NPU model runner's plan mode, dense test weights; from cnn_plan.py\n"
        (a.out / f"{stem}.txt").write_text(head + key + "\n", encoding="ascii", newline="\n")
        if prelus:
            relu = "\n".join(plan(ops, out, relu_only=True)[0])
            (a.out / f"{stem}_relu.txt").write_text(head.replace("plan mode", "plan mode, without its PReLU nodes") + relu + "\n",
                                                   encoding="ascii", newline="\n")
        rows.append(f"{stem}\t{','.join(s for s in stems if s != stem) or '-'}\t{wide}\t{'/'.join(map(str, kernels))}\t{prelus}\t{macs}")
    (a.out / "nets.tsv").write_text("\n".join(rows) + "\n", encoding="ascii", newline="\n")
    print("\n".join(rows))


if __name__ == "__main__":
    sys.exit(main())
