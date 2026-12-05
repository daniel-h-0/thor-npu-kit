"""One row of docs/REPORTS.md from an owner's thor-npu-check.txt (the check's own report, sent back by a volunteer).

    python tools/report_row.py thor-npu-check.txt [more reports ...]

The reports come from other people: only the check's own lines are read, every value is cut to what the table needs, and nothing in a report is run.
"""
import re
import sys
from pathlib import Path

HEADER = ("| Check | Firmware | Kernel | Chip | NSP, subset | NPU entry | Module fits | SELinux | Answer |\n"
          "|---|---|---|---|---|---|---|---|---|")   # (docs/REPORTS.md adds a last column by hand: whose report, and when)
ANSWERS = (("made for exactly this", "switched off, the unlock is made for it"), ("would refuse", "switched off, would refuse"),
           ("switched on already", "on already"), ("no NPU entry", "no NPU entry"))


def clean(s: str, n: int = 60) -> str:
    return re.sub(r"[^\x20-\x7e]", "", s).replace("|", "/").strip()[:n]


def parse(text: str) -> dict:
    lines = [l.strip() for l in text.lstrip("﻿").splitlines()]
    while lines and not lines[0]:
        lines.pop(0)   # (pasted text often starts with blank lines, and forum code blocks indent)
    m = re.fullmatch(r"Thor NPU check (\d+)", lines[0]) if lines else None
    if not m:
        raise ValueError("not a report of the Thor NPU check")
    r = {"check": m.group(1), "entries": []}
    for line in lines:
        key, _, value = line.partition(": ")
        if key == "NPU entry":
            r["entries"].append(value)
        elif key in ("firmware", "kernel", "chip", "chip's partly good blocks", "started as", "the unlock's module fits this kernel", "ANSWER"):
            r[key] = value
    return r


def row(text: str) -> str:
    r = parse(text)
    fw = r.get("firmware", "")
    m = re.match(r"Thor_V([\d.]+)_(\d{4})(\d\d)(\d\d)", fw)
    firmware = f"{m.group(1)} ({m.group(2)}-{m.group(3)}-{m.group(4)})" if m else fw
    kernel = re.sub(r"-g[0-9a-f]+$", "", r.get("kernel", ""))
    chip = r.get("chip", "").split(", ")
    chip = f"{chip[-1]}, {chip[2]}" if len(chip) >= 4 else ", ".join(chip)
    nsp = re.match(r"nsp (\S+), subset_parts (\S+)", r.get("chip's partly good blocks", ""))
    entries = "; ".join(re.sub(r"@32300000, .*, status ", ": ", e) for e in r["entries"]) or "none"
    selinux = r.get("started as", "").rpartition("SELinux ")[2]
    fits = r.get("the unlock's module fits this kernel", "not checked (check 1)")
    answer = next((short for words, short in ANSWERS if words in r.get("ANSWER", "")), r.get("ANSWER", ""))
    cells = (r["check"], firmware, kernel, chip, f"{nsp.group(1)}, {nsp.group(2)}" if nsp else "", entries, fits, selinux, answer)
    return "| " + " | ".join(clean(c) for c in cells) + " |"


if __name__ == "__main__":
    print(HEADER)
    for p in sys.argv[1:]:
        print(row(Path(p).read_text(encoding="utf-8", errors="replace")))
