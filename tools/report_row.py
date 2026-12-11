# SPDX-License-Identifier: GPL-3.0-or-later
"""One row of docs/REPORTS.md from an owner's thor-npu-check.txt (the check's own report, sent back by a volunteer), or from the one line
the check prints off a Thor (since app 0.6.1 it writes no report there).

    python tools/report_row.py thor-npu-check.txt [more reports ...]

The reports come from other people: only the check's own lines are read, every value is cut to what the table needs, and nothing in a report is run.
"""
import re
import sys
from pathlib import Path

HEADER = ("| Run | Unit | Check | Firmware | Kernel | Chip | NSP, subset | NPU entry | cDSP | CRCs | SELinux | Result |\n"
          "|" + "---|" * 12)
ANSWERS = (("made for exactly this", "switched off, the unlock is made for it"), ("would refuse", "switched off, would refuse"),
           ("switched on already", "on already"), ("no NPU entry", "no NPU entry"))


def clean(s: str, n: int = 60) -> str:
    # Treat submissions as text, including Markdown images, links, HTML and escapes.
    return re.sub(r"[^A-Za-z0-9 .,:/+_()'=-]", "", s.replace("|", "/")).strip()[:n]


NOT_THOR = re.compile(r"RESULT: not-thor: this is not an AYN Thor(?: or Odin2 Portal)? \((.*)\): nothing was written or changed")


def device(answer: str) -> str:
    """The maker and model a not-thor answer names (the one line, or a check 4 report's ANSWER before 0.6.1)."""
    m = re.search(r"this is not an AYN Thor(?: or Odin2 Portal)? \((.*)\):", answer)
    return m.group(1).strip(" ,") if m else ""


def parse(text: str) -> dict:
    lines = [l.strip() for l in text.lstrip("﻿").splitlines()]
    while lines and not lines[0]:
        lines.pop(0)   # (pasted text often starts with blank lines, and forum code blocks indent)
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) == 1 and NOT_THOR.fullmatch(lines[0]):
        return {"check": "4", "entries": [], "RESULT": "not-thor", "device": device(lines[0])}
    m = re.fullmatch(r"Thor NPU check (\d+)", lines[0]) if lines else None
    if not m:
        raise ValueError("not a report of the Thor NPU check")
    r = {"check": m.group(1), "entries": []}
    for line in lines:
        key, _, value = line.partition(": ")
        if key == "NPU entry":
            r["entries"].append(value)
        elif key in ("firmware", "kernel", "chip", "chip's partly good blocks", "started as", "the unlock's module fits this kernel", "cDSP state", "RESULT", "ANSWER"):
            if key in r:
                raise ValueError("duplicate field: " + key)
            r[key] = value
    required = ["firmware", "kernel", "chip", "chip's partly good blocks", "started as", "ANSWER"]
    if r["check"] != "1":
        required.append("the unlock's module fits this kernel")
    if r["check"] not in ("1", "2", "3"):
        required.extend(["cDSP state", "RESULT"])
        if r.get("RESULT") not in ("running", "offline", "eligible", "unknown", "blocked", "not-thor"):
            raise ValueError("unknown or missing result")
    if any(not r.get(k) for k in required):
        raise ValueError("incomplete check report")
    return r


def row(text: str) -> str:
    r = parse(text)
    if "device" in r:   # the one line a check prints off a Thor: there is nothing else to read
        cells = ("pending", "pending", r["check"]) + ("",) * 8 + ("not-thor: " + (r["device"] or "unnamed device"),)
        return "| " + " | ".join(clean(c) for c in cells) + " |"
    fw = r.get("firmware", "")
    m = re.match(r"(Thor|Odin2Portal)_V([\d.]+)_(\d{4})(\d\d)(\d\d)", fw)
    if m:
        prefix = "" if m.group(1) == "Thor" else "Odin2Portal "
        firmware = f"{prefix}{m.group(2)} ({m.group(3)}-{m.group(4)}-{m.group(5)})"
    else:
        firmware = fw
    kernel = re.sub(r"-g[0-9a-f]+$", "", r.get("kernel", ""))
    chip = r.get("chip", "").split(", ")
    chip = f"{chip[-1]}, {chip[2]}" if len(chip) >= 4 else ", ".join(chip)
    nsp = re.match(r"nsp (\S+), subset_parts (\S+)", r.get("chip's partly good blocks", ""))
    entries = "; ".join(re.sub(r"@32300000, .*, status ", ": ", e) for e in r["entries"]) or "none"
    selinux = r.get("started as", "").rpartition("SELinux ")[2]
    fits = r.get("the unlock's module fits this kernel", "not checked (check 1)")
    answer = next((short for words, short in ANSWERS if words in r.get("ANSWER", "")), r.get("ANSWER", ""))
    result = r.get("RESULT", answer)
    if result == "not-thor":   # (a check 4 report from before 0.6.1: its ANSWER names the device)
        result = "not-thor: " + (device(r.get("ANSWER", "")) or "unnamed device")
    cells = ("pending", "pending", r["check"], firmware, kernel, chip, f"{nsp.group(1)}, {nsp.group(2)}" if nsp else "", entries, r.get("cDSP state", "unrecorded"), fits, selinux, result)
    return "| " + " | ".join(clean(c) for c in cells) + " |"


if __name__ == "__main__":
    print(HEADER)
    for p in sys.argv[1:]:
        print(row(Path(p).read_text(encoding="utf-8", errors="replace")))
