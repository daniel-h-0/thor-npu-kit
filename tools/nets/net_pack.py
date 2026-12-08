# SPDX-License-Identifier: GPL-3.0-or-later
"""A network's .net file (the text that the kit's Upscaling demo reads with demo/net.c) from the converter's files: the plan
and two calibrations of the same 8-bit network, one on 540p pictures and one on 720p (cnn_npu.py write on each dump, or
artcnn_npu.py), as the shipped artcnn-c4f16.net and fsrcnnx-16-0-4-1.net were made.
  net_pack.py <id> <plan.txt> <quant_540.txt> <quant_720.txt> <header.txt> <out.net> [--cnn <net.cnn>]
The file: the header's lines as comments, 'id', the plan, then 'ranges q540 0' (pictures of up to 600 rows) with every activation's
encoding, the weights (per output channel), the biases and the PReLU slopes, then 'ranges q720 601' with its own encodings and biases.
Weights and slopes do not depend on the pictures, so both calibrations must hold the same ones, or nothing is written.
--cnn: the network's .cnn (cnn_export.py or zoo_export.py). Each Hardtanh(0, 1) result must then be encoded as exactly 0..1 (scale
1/255, offset 0) in both sets, as cnn_npu.py write pins it. The answer always must be.
"""
import argparse
import sys
from pathlib import Path

SETS = (("q540", 0), ("q720", 601))
EXACT = 1.0 / 255


def read_plan(path):
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    out = [l.split()[1] for l in lines if l.split()[0] == "out"]
    if len(out) != 1 or lines[-1].split()[0] != "out":
        raise SystemExit(f"{path}: the plan must end with its one 'out' line")
    return lines, out[0]


def read_quant(path):
    """{'act': {node: (scale text, offset text)}, 'rest': [(kind, node, line)], in the file's order}"""
    act, rest = {}, []
    for l in Path(path).read_text(encoding="utf-8").splitlines():
        if not l.strip() or l.startswith("#"):
            continue
        kind, node = l.split()[:2]
        if kind == "act":
            act[node] = tuple(l.split()[2:4])
        elif kind in ("w", "v", "b", "alpha"):
            rest.append((kind, node, l.strip()))
        else:
            raise SystemExit(f"{path}: unknown line kind {kind!r}")
    return act, rest


def exact(enc):
    return abs(float(enc[0]) - EXACT) < 1e-12 and int(enc[1]) == 0


def pack(net_id, plan_path, q540_path, q720_path, header_lines, clipped=()):
    plan, answer = read_plan(plan_path)
    sets = [read_quant(q540_path), read_quant(q720_path)]
    (a5, r5), (a7, r7) = sets
    if set(a5) != set(a7):
        raise SystemExit("the two calibrations encode different nodes")
    for kind in ("w", "v", "alpha"):
        if [x for x in r5 if x[0] == kind] != [x for x in r7 if x[0] == kind]:
            raise SystemExit(f"the two calibrations hold different {kind!r} lines: not the same 8-bit network")
    if [x[1] for x in r5 if x[0] == "b"] != [x[1] for x in r7 if x[0] == "b"]:
        raise SystemExit("the two calibrations have biases for different nodes")
    for (name, _), (act, _) in zip(SETS, sets):
        for node in [answer, *clipped]:
            if node not in act or not exact(act[node]):
                raise SystemExit(f"{name}: {node} is not encoded as exactly 0..1 (1/255, 0): {act.get(node)}")
    for h in header_lines:
        if "\n" in h:
            raise SystemExit("a header line holds a line break")
    lines = [f"# {h}" if h else "#" for h in header_lines]
    lines += [f"id {net_id}", *plan]
    for (name, rows), (act, rest) in zip(SETS, sets):
        lines.append(f"ranges {name} {rows}")
        lines += [f"act {n} {s} {o}" for n, (s, o) in act.items()]
        lines += [line for kind, _, line in rest if name == "q540" or kind == "b"]
    return "\n".join(lines) + "\n"


def unpack(text, set_name="q540"):
    """A .net file's text back to one set's plan and quant.txt texts (cnn_npu.py Q8.read's form): the plan lines, then that set's act
    and b lines with the w, v and alpha lines every set shares. (net_picture.py renders with it.)"""
    plan, shared, sets, cur = [], [], {}, None
    for line in text.splitlines():
        p = line.split()
        if not p or p[0].startswith("#") or p[0] == "id":
            continue
        if p[0] in ("conv", "prelu", "add", "out"):
            plan.append(line.strip())
        elif p[0] == "ranges":
            cur = p[1]
            sets[cur] = []
        elif p[0] in ("act", "b"):
            sets.setdefault(cur, []).append(line.strip())
        elif p[0] in ("w", "v", "alpha"):
            shared.append(line.strip())
        else:
            raise SystemExit(f"unknown line kind {p[0]!r}")
    if set_name not in sets:
        raise SystemExit(f"no set {set_name!r}: {sorted(k for k in sets if k)}")
    return "\n".join(plan) + "\n", "\n".join(sets[set_name] + shared) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("plan")
    ap.add_argument("quant_540")
    ap.add_argument("quant_720")
    ap.add_argument("header", help="a text file: each line becomes a comment line")
    ap.add_argument("out", type=Path)
    ap.add_argument("--cnn", type=Path)
    a = ap.parse_args()
    clipped = ()
    if a.cnn:
        sys.path.insert(0, str(Path(__file__).resolve().parent))   # (python -I leaves the script's folder off the path)
        import cnn_npu
        nodes, _ = cnn_npu.network(a.cnn)
        clipped = tuple(n["name"] for n in nodes if n.get("clip"))
    header = Path(a.header).read_text(encoding="utf-8").splitlines()
    text = pack(a.id, a.plan, a.quant_540, a.quant_720, header, clipped)
    a.out.write_bytes(text.encode("utf-8"))
    print(f"{a.out.name}: {len(text.encode('utf-8'))} bytes, {len(clipped)} Hardtanh results checked")


if __name__ == "__main__":
    main()
