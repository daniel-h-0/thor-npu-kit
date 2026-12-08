# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate exported intake records and generate public CC0 dataset files + static GitHub Pages viewer.

    python tools/publish_dataset.py export.json --out <public-repo-dir> [--include-pending]

Reads sanitized JSON exported by intake/src/worker.js (GET /v1/export), re-validates every report
against schema/report-v1.schema.json via tools/validate_report.py, writes deterministic JSONL/CSV
datasets split into Thor (primary) and Other Android devices (secondary), aggregates summary.json,
and emits a zero-dependency static dashboard under site/index.html.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
import validate_report as vr  # noqa: E402

NET_IDS = (
    "artcnn-c4f16",
    "fsrcnnx-16-0-4-1",
    "sesr-m5",
    "sesr-m7",
    "sesr-m11",
    "quicksrnet-small",
    "quicksrnet-medium",
    "quicksrnet-large",
    "quicksrnet-small-guard",
    "quicksrnet-medium-guard",
)

UNIT_ALIAS_RE = re.compile(r"^(thor|other)-\d{4,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _median(vals: list[float]) -> float | None:
    return round(float(statistics.median(vals)), 3) if vals else None


def _sanitize_record(raw: Any, schema: dict[str, Any], include_pending: bool) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(raw, dict):
        return None, "record is not an object"
    status = raw.get("status", "approved")
    if status == "rejected":
        return None, None
    if status == "pending" and not include_pending:
        return None, None
    if status not in ("approved", "pending"):
        return None, f"unexpected status {status!r}"

    alias = raw.get("unit_alias")
    if not isinstance(alias, str) or not UNIT_ALIAS_RE.fullmatch(alias):
        return None, f"invalid unit_alias {alias!r}"
    sub_date = raw.get("submitted_date")
    upd_date = raw.get("updated_date", sub_date)
    if not isinstance(sub_date, str) or not DATE_RE.fullmatch(sub_date):
        return None, f"invalid submitted_date {sub_date!r}"
    if not isinstance(upd_date, str) or not DATE_RE.fullmatch(upd_date):
        return None, f"invalid updated_date {upd_date!r}"

    report = raw.get("report")
    errs = vr.validate_report(report, schema)
    if errs:
        return None, f"report validation failed: {'; '.join(errs[:3])}"

    device_class = report["meta"]["device_class"]
    if not alias.startswith(device_class + "-"):
        return None, f"unit_alias {alias!r} disagrees with device_class {device_class!r}"

    return {
        "unit_alias": alias,
        "submitted_date": sub_date,
        "updated_date": upd_date,
        "report": report,
    }, None


def _thor_csv_row(rec: dict[str, Any]) -> dict[str, Any]:
    r = rec["report"]
    chk = r.get("check") or {}
    sw = r.get("switch_on") or {}
    st = r.get("selftest") or {}
    vec = st.get("vector") or {}
    fr = st.get("frame") or {}
    ten = st.get("tensor") or {}
    dsp = r.get("dsp") or {}
    qnn = r.get("qnn_upscalers") or {}

    timings = {t["multiplier"]: t for t in (fr.get("timings") or [])}
    widths = {w["channels"]: w for w in (ten.get("widths") or [])}
    nets = {n["id"]: n for n in (qnn.get("networks") or [])}

    row: dict[str, Any] = {
        "unit_alias": rec["unit_alias"],
        "submitted_date": rec["submitted_date"],
        "updated_date": rec["updated_date"],
        "kit_version": r["meta"]["kit_version"],
        "firmware": chk.get("firmware", ""),
        "kernel": chk.get("kernel", ""),
        "selinux": chk.get("selinux", ""),
        "bootloader": chk.get("bootloader_state", ""),
        "chip_sku": chk.get("chip_sku", ""),
        "nsp": chk.get("nsp", ""),
        "subset_parts": chk.get("subset_parts", ""),
        "cdsp_state": chk.get("cdsp_state", ""),
        "module_crc_fit": chk.get("module_crc_fit", ""),
        "check_result": chk.get("result", ""),
        "switch_on_status": sw.get("status", ""),
        "vector_status": vec.get("status", ""),
        "lsfg_status": fr.get("status", ""),
        "lsfg_2x_ms": timings.get(2, {}).get("mean_ms", ""),
        "lsfg_3x_ms": timings.get(3, {}).get("mean_ms", ""),
        "lsfg_4x_ms": timings.get(4, {}).get("mean_ms", ""),
        "lsfg_psnr_db": fr.get("psnr_db", "") if fr.get("psnr_db") is not None else "",
        "lsfg_checksum": fr.get("motion_checksum", "") or "",
        "tensor_status": ten.get("status", ""),
        "tensor_8_status": widths.get(8, {}).get("status", ""),
        "tensor_16_status": widths.get(16, {}).get("status", ""),
        "tensor_24_status": widths.get(24, {}).get("status", ""),
        "tensor_32_status": widths.get(32, {}).get("status", ""),
        "tensor_32_mod8_mask": widths.get(32, {}).get("channel_mod8_mask", "") if widths.get(32, {}).get("channel_mod8_mask") is not None else "",
        "dsp_generation": dsp.get("generation", "") or "",
        "dsp_hvx_128b": dsp.get("hvx_128b", "") if dsp.get("hvx_128b") is not None else "",
        "dsp_vtcm_bytes": dsp.get("vtcm_page_bytes", "") if dsp.get("vtcm_page_bytes") is not None else "",
        "qnn_ok": qnn.get("ok", "") if qnn else "",
        "qnn_of": qnn.get("of", "") if qnn else "",
    }
    for nid in NET_IDS:
        n = nets.get(nid) or {}
        row[f"qnn_{nid}_status"] = n.get("status", "")
        row[f"qnn_{nid}_ms"] = n.get("exec_mean_ms", "") if n.get("exec_mean_ms") is not None else ""
    return row


def _other_csv_row(rec: dict[str, Any]) -> dict[str, Any]:
    r = rec["report"]
    d = r["device"]
    soc0 = d.get("soc0") or {}
    dsp = r.get("dsp") or {}
    return {
        "unit_alias": rec["unit_alias"],
        "submitted_date": rec["submitted_date"],
        "kit_version": r["meta"]["kit_version"],
        "manufacturer": d["manufacturer"],
        "model": d["model"],
        "soc_manufacturer": d.get("soc_manufacturer") or "",
        "soc_model": d.get("soc_model") or "",
        "android_release": d["android_release"],
        "sdk_int": d["sdk_int"],
        "soc0_machine": soc0.get("machine") or "",
        "soc0_id": soc0.get("soc_id") or "",
        "fastrpc_cdsp_node": d["fastrpc_cdsp_node"],
        "libcdsprpc_listed": d["libcdsprpc_listed"],
        "dsp_answered": dsp.get("answered", ""),
        "dsp_generation": dsp.get("generation") or "",
        "dsp_unsigned_pd": dsp.get("unsigned_pd", "") if dsp.get("unsigned_pd") is not None else "",
        "dsp_hvx_128b": dsp.get("hvx_128b", "") if dsp.get("hvx_128b") is not None else "",
        "dsp_vtcm_bytes": dsp.get("vtcm_page_bytes", "") if dsp.get("vtcm_page_bytes") is not None else "",
    }


def build_summary(thor_records: list[dict[str, Any]], other_records: list[dict[str, Any]], generated_date: str) -> dict[str, Any]:
    by_result: Counter[str] = Counter()
    by_firmware: Counter[str] = Counter()
    by_sku: Counter[str] = Counter()
    by_subset: Counter[str] = Counter()
    by_selinux: Counter[str] = Counter()
    by_boot: Counter[str] = Counter()
    vec_counts: Counter[str] = Counter()

    lsfg_with_dll = 0
    lsfg_no_dll = 0
    lsfg_checksums: Counter[str] = Counter()
    lsfg_psnrs: list[float] = []
    lsfg_times: dict[int, list[float]] = defaultdict(list)
    lsfg_fast: Counter[int] = Counter()

    tensor_runs = 0
    tensor_status: Counter[str] = Counter()
    tensor_widths: dict[int, dict[str, Any]] = {
        w: {"exact": 0, "wrong": 0, "failed": 0, "crashed": 0, "repeat_varied": 0, "mod8_slot_counts": [0] * 8}
        for w in (8, 16, 24, 32)
    }

    qnn_runs = 0
    qnn_all_ok = 0
    qnn_partial = 0
    qnn_none_ok = 0
    qnn_nets: dict[str, dict[str, Any]] = {
        nid: {"ok": 0, "failed": 0, "refused": 0, "not_tested": 0, "repeats_differ": 0, "exec_ms": [], "prep_ms": [], "psnr_db": []}
        for nid in NET_IDS
    }

    for rec in thor_records:
        r = rec["report"]
        chk = r.get("check")
        if chk:
            by_result[chk["result"]] += 1
            by_firmware[chk["firmware"]] += 1
            if chk.get("chip_sku"):
                by_sku[chk["chip_sku"]] += 1
            if chk.get("subset_parts"):
                by_subset[chk["subset_parts"]] += 1
            by_selinux[chk["selinux"]] += 1
            by_boot[chk["bootloader_state"]] += 1

        st = r.get("selftest")
        if st:
            vec_counts[st["vector"]["status"]] += 1
            fr = st["frame"]
            if fr["status"] == "skipped_no_dll":
                lsfg_no_dll += 1
            elif fr["status"] in ("works", "fault", "incomplete"):
                lsfg_with_dll += 1
                if fr.get("motion_checksum"):
                    lsfg_checksums[fr["motion_checksum"]] += 1
                if fr.get("psnr_db") is not None:
                    lsfg_psnrs.append(float(fr["psnr_db"]))
                for tm in fr.get("timings") or []:
                    mult = tm["multiplier"]
                    lsfg_times[mult].append(float(tm["mean_ms"]))
                    if tm["verdict"] == "fast_enough":
                        lsfg_fast[mult] += 1

            ten = st["tensor"]
            if ten["status"] != "not_run":
                tensor_runs += 1
                tensor_status[ten["status"]] += 1
                for w in ten.get("widths") or []:
                    slot = tensor_widths[w["channels"]]
                    slot[w["status"]] += 1
                    if w.get("repeat_status") == "varied":
                        slot["repeat_varied"] += 1
                    mask = w.get("channel_mod8_mask")
                    if isinstance(mask, int):
                        for b in range(8):
                            if mask & (1 << b):
                                slot["mod8_slot_counts"][b] += 1

        qnn = r.get("qnn_upscalers")
        if qnn:
            qnn_runs += 1
            if qnn["ok"] == qnn["of"]:
                qnn_all_ok += 1
            elif qnn["ok"] > 0:
                qnn_partial += 1
            else:
                qnn_none_ok += 1
            for n in qnn["networks"]:
                d = qnn_nets[n["id"]]
                d[n["status"]] += 1
                if n.get("repeats_differ"):
                    d["repeats_differ"] += 1
                if n.get("exec_mean_ms") is not None:
                    d["exec_ms"].append(float(n["exec_mean_ms"]))
                if n.get("prepare_ms") is not None:
                    d["prep_ms"].append(float(n["prepare_ms"]))
                if n.get("psnr_npu_db") is not None:
                    d["psnr_db"].append(float(n["psnr_npu_db"]))

    qnn_summary = {}
    for nid, d in qnn_nets.items():
        qnn_summary[nid] = {
            "ok": d["ok"],
            "failed": d["failed"],
            "refused": d["refused"],
            "not_tested": d["not_tested"],
            "repeats_differ": d["repeats_differ"],
            "exec_median_ms": _median(d["exec_ms"]),
            "exec_min_ms": round(min(d["exec_ms"]), 3) if d["exec_ms"] else None,
            "exec_max_ms": round(max(d["exec_ms"]), 3) if d["exec_ms"] else None,
            "prepare_median_ms": _median(d["prep_ms"]),
            "psnr_median_db": _median(d["psnr_db"]),
        }

    lsfg_timings_summary = {}
    for mult in (2, 3, 4):
        vals = lsfg_times[mult]
        lsfg_timings_summary[f"{mult}x"] = {
            "n": len(vals),
            "median_ms": _median(vals),
            "min_ms": round(min(vals), 3) if vals else None,
            "max_ms": round(max(vals), 3) if vals else None,
            "fast_enough": lsfg_fast[mult],
        }

    other_soc: Counter[str] = Counter()
    other_gen: Counter[str] = Counter()
    other_unsigned = 0
    for rec in other_records:
        d = rec["report"]["device"]
        soc = d.get("soc_model") or (d.get("soc0") or {}).get("machine") or "unknown"
        other_soc[soc] += 1
        dsp = rec["report"].get("dsp")
        if dsp:
            if dsp.get("generation"):
                other_gen[dsp["generation"]] += 1
            if dsp.get("unsigned_pd") == 1:
                other_unsigned += 1

    return {
        "schema_version": 1,
        "license": "CC0-1.0",
        "generated_date": generated_date,
        "thor": {
            "distinct_units": len({r["unit_alias"] for r in thor_records}),
            "total_records": len(thor_records),
            "by_check_result": dict(by_result.most_common()),
            "by_firmware": dict(by_firmware.most_common()),
            "by_chip_sku": dict(by_sku.most_common()),
            "by_subset_parts": dict(by_subset.most_common()),
            "by_selinux": dict(by_selinux.most_common()),
            "by_bootloader_state": dict(by_boot.most_common()),
            "vector_status": dict(vec_counts.most_common()),
            "lsfg": {
                "runs_with_dll": lsfg_with_dll,
                "runs_without_dll": lsfg_no_dll,
                "psnr_median_db": _median(lsfg_psnrs),
                "motion_checksums": dict(lsfg_checksums.most_common()),
                "timings": lsfg_timings_summary,
            },
            "tensor": {
                "runs": tensor_runs,
                "status_counts": dict(tensor_status.most_common()),
                "by_width": {str(k): v for k, v in tensor_widths.items()},
            },
            "qnn_upscalers": {
                "runs": qnn_runs,
                "all_exact": qnn_all_ok,
                "partial": qnn_partial,
                "none_exact": qnn_none_ok,
                "by_network": qnn_summary,
            },
        },
        "other_devices": {
            "distinct_units": len({r["unit_alias"] for r in other_records}),
            "total_records": len(other_records),
            "by_soc_model": dict(other_soc.most_common()),
            "by_hexagon_generation": dict(other_gen.most_common()),
            "unsigned_pd_yes": other_unsigned,
        },
    }


DASHBOARD_HTML = """<!doctype html>
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Thor NPU Kit — Community Hardware &amp; Benchmark Dataset</title>
<style>
  :root { --bg:#111317; --card:#1b1e24; --line:#2a2e36; --text:#e8eaed; --dim:#9aa0a6; --good:#5bd68b; --warn:#f2b84b; --bad:#f26b6b; --info:#6bb7f2; --accent:#3d7bd9; }
  * { box-sizing:border-box; }
  body { margin:0; font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--text); }
  main { max-width:1040px; margin:0 auto; padding:24px 16px 56px; }
  h1 { margin:0 0 6px; font-size:1.75rem; }
  h2 { margin:0 0 12px; font-size:1.15rem; }
  p.lead { margin:0 0 16px; color:var(--dim); }
  .tabs { display:flex; gap:8px; margin:16px 0; flex-wrap:wrap; }
  .tab { background:transparent; color:var(--dim); border:1px solid var(--line); border-radius:20px; padding:7px 16px; cursor:pointer; font:inherit; font-weight:600; }
  .tab.active { background:var(--accent); color:#fff; border-color:var(--accent); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-bottom:14px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:16px; margin-bottom:14px; }
  .stat-val { font-size:1.7rem; font-weight:700; }
  .stat-lbl { color:var(--dim); font-size:0.85rem; }
  table { width:100%; border-collapse:collapse; font-size:0.9rem; }
  th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
  th { color:var(--dim); font-weight:600; }
  .mono { font-family:ui-monospace,SFMono-Regular,Consolas,monospace; font-size:0.85rem; }
  .pill { display:inline-block; padding:2px 9px; border-radius:12px; font-size:0.8rem; font-weight:600; border:1px solid var(--line); }
  .good { color:var(--good); border-color:var(--good); }
  .warn { color:var(--warn); border-color:var(--warn); }
  .bad { color:var(--bad); border-color:var(--bad); }
  .muted { color:var(--dim); font-size:0.88rem; }
  .downloads a { color:var(--info); margin-right:16px; text-decoration:none; }
  .downloads a:hover { text-decoration:underline; }
  .hidden { display:none; }
  .scroll { overflow-x:auto; }
</style>
</head>
<body>
<main>
  <h1>Thor NPU Kit — Community Dataset</h1>
  <p class="lead">Opt-in, anonymized compatibility &amp; Hexagon V73 NPU benchmark reports contributed by handheld owners. Published under <strong>CC0 1.0 (Public Domain)</strong>.</p>
  <div class="downloads muted" id="meta-line">Loading dataset summary...</div>

  <div class="tabs">
    <button class="tab active" id="tab-thor" type="button">AYN Thor (Primary)</button>
    <button class="tab" id="tab-other" type="button">Other Android Devices</button>
    <button class="tab" id="tab-privacy" type="button">Privacy &amp; Methodology</button>
  </div>

  <section id="view-thor">
    <div class="grid" id="thor-stats"></div>
    <div class="card"><h2>Compatibility &amp; Firmware Breakdown</h2><div class="scroll" id="thor-compat"></div></div>
    <div class="card"><h2>LSFG 1080p Frame Generation (HVX Vector Unit)</h2><div class="scroll" id="thor-lsfg"></div></div>
    <div class="card"><h2>HMX Tensor Unit (Copy Convolutions &amp; Channel Mod-8 Slots)</h2><div class="scroll" id="thor-tensor"></div></div>
    <div class="card"><h2>QNN 2.52 Neural Upscalers (540p &rarr; 1080p)</h2><div class="scroll" id="thor-qnn"></div></div>
  </section>

  <section id="view-other" class="hidden">
    <div class="grid" id="other-stats"></div>
    <div class="card"><h2>Reported Non-Thor Android Devices (Rootless DSP Query)</h2><div class="scroll" id="other-table"></div></div>
  </section>

  <section id="view-privacy" class="hidden">
    <div class="card">
      <h2>Anonymization, License &amp; Caveats</h2>
      <p>Every record is built on-device from a strict allow-list schema (<span class="mono">report-v1</span>). No serial numbers, accounts, file paths, install tokens, raw logs, <span class="mono">Lossless.dll</span> files, screenshots, IP addresses, or exact die coordinates are included in this dataset.</p>
      <p>Duplicate prevention uses a one-way server-peppered hash of Android's app-scoped ID privately on the intake server so repeat runs update one unit rather than inflating counts; no hash is ever exported here.</p>
      <p class="muted"><strong>Sample bias note:</strong> Volunteer reports are self-selected and may skew toward enthusiasts, rooted units, or specific firmware builds. Single-scene synthetic benchmark numbers measure NPU arithmetic and timing consistency rather than full in-game latency.</p>
      <p class="downloads">
        <a href="./data/thor-reports.jsonl">thor-reports.jsonl</a>
        <a href="./data/thor-reports.csv">thor-reports.csv</a>
        <a href="./data/other-devices.jsonl">other-devices.jsonl</a>
        <a href="./data/other-devices.csv">other-devices.csv</a>
        <a href="./data/summary.json">summary.json</a>
      </p>
    </div>
  </section>
</main>
<script>
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
}
function statCard(val, lbl) {
  return `<div class="card"><div class="stat-val">${esc(val)}</div><div class="stat-lbl">${esc(lbl)}</div></div>`;
}
function kvTable(titleA, titleB, obj) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return `<p class="muted">No data recorded yet.</p>`;
  return `<table><thead><tr><th>${esc(titleA)}</th><th>${esc(titleB)}</th></tr></thead><tbody>`
    + entries.map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")
    + `</tbody></table>`;
}
async function load() {
  const res = await fetch("./data/summary.json");
  const s = await res.json();
  const t = s.thor, o = s.other_devices;
  document.getElementById("meta-line").innerHTML =
    `Updated <strong>${esc(s.generated_date)}</strong> &middot; License: <strong>${esc(s.license)}</strong> &middot; `
    + `<a href="./data/thor-reports.jsonl">Thor JSONL</a><a href="./data/thor-reports.csv">Thor CSV</a>`
    + `<a href="./data/summary.json">summary.json</a>`;

  document.getElementById("thor-stats").innerHTML =
    statCard(t.distinct_units, "Distinct AYN Thor units")
    + statCard(t.total_records, "Firmware records")
    + statCard(t.lsfg.runs_with_dll, "LSFG benchmarks")
    + statCard(t.qnn_upscalers.runs, "Check QNN runs");

  document.getElementById("thor-compat").innerHTML =
    kvTable("Check Result", "Records", t.by_check_result)
    + "<br>" + kvTable("Firmware", "Records", t.by_firmware)
    + "<br>" + kvTable("Chip SKU", "Records", t.by_chip_sku);

  const lRows = ["2x", "3x", "4x"].map((m) => {
    const g = t.lsfg.timings[m] || {};
    return `<tr><td class="mono">${m}</td><td>${g.n || 0}</td><td>${g.median_ms ?? "&mdash;"} ms</td><td>${g.min_ms ?? "&mdash;"} &ndash; ${g.max_ms ?? "&mdash;"} ms</td><td>${g.fast_enough || 0}</td></tr>`;
  }).join("");
  document.getElementById("thor-lsfg").innerHTML =
    `<p class="muted">With Lossless.dll: ${t.lsfg.runs_with_dll} &middot; Without DLL: ${t.lsfg.runs_without_dll} &middot; Median PSNR: ${t.lsfg.psnr_median_db ?? "—"} dB</p>`
    + `<table><thead><tr><th>Multiplier</th><th>Samples</th><th>Median</th><th>Range</th><th>Fast enough (120 Hz)</th></tr></thead><tbody>${lRows}</tbody></table>`
    + `<br>` + kvTable("Observed Motion Checksums (CRC-32)", "Runs", t.lsfg.motion_checksums);

  const wRows = ["8", "16", "24", "32"].map((ch) => {
    const w = t.tensor.by_width[ch] || {};
    const slots = (w.mod8_slot_counts || []).map((c, i) => c ? `${i}:${c}` : "").filter(Boolean).join(", ") || "none";
    return `<tr><td class="mono">${ch} ch</td><td>${w.exact || 0}</td><td>${w.wrong || 0}</td><td>${w.repeat_varied || 0}</td><td class="mono">${esc(slots)}</td></tr>`;
  }).join("");
  document.getElementById("thor-tensor").innerHTML =
    `<table><thead><tr><th>Width</th><th>Exact</th><th>Faulted</th><th>Varied on repeat</th><th>Affected channel%8 slots</th></tr></thead><tbody>${wRows}</tbody></table>`;

  const qRows = Object.entries(t.qnn_upscalers.by_network || {}).map(([id, n]) =>
    `<tr><td class="mono">${esc(id)}</td><td>${n.ok}</td><td>${n.failed}</td><td>${n.repeats_differ}</td><td>${n.exec_median_ms ?? "&mdash;"} ms</td><td>${n.psnr_median_db ?? "&mdash;"} dB</td></tr>`
  ).join("");
  document.getElementById("thor-qnn").innerHTML =
    `<p class="muted">All exact: ${t.qnn_upscalers.all_exact} &middot; Partial: ${t.qnn_upscalers.partial} &middot; None exact: ${t.qnn_upscalers.none_exact}</p>`
    + `<table><thead><tr><th>Network</th><th>Exact</th><th>Wrong</th><th>Varied</th><th>Median QNN execute</th><th>Median PSNR</th></tr></thead><tbody>${qRows}</tbody></table>`;

  document.getElementById("other-stats").innerHTML =
    statCard(o.distinct_units, "Distinct non-Thor devices")
    + statCard(o.total_records, "Total reports")
    + statCard(o.unsigned_pd_yes, "Unsigned PD supported");
  document.getElementById("other-table").innerHTML =
    kvTable("SoC Model", "Records", o.by_soc_model) + "<br>" + kvTable("Hexagon Generation", "Records", o.by_hexagon_generation);
}
for (const name of ["thor", "other", "privacy"]) {
  document.getElementById("tab-" + name).addEventListener("click", () => {
    for (const n of ["thor", "other", "privacy"]) {
      document.getElementById("tab-" + n).classList.toggle("active", n === name);
      document.getElementById("view-" + n).classList.toggle("hidden", n !== name);
    }
  });
}
load().catch((e) => { document.getElementById("meta-line").textContent = "Failed to load summary.json: " + e; });
</script>
</body>
</html>
"""


def publish(export_data: dict[str, Any], out_dir: Path, include_pending: bool = False, generated_date: str | None = None) -> dict[str, Any]:
    schema = vr.load_schema()
    records = export_data.get("records")
    if not isinstance(records, list):
        raise ValueError("export payload missing 'records' list")

    thor: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    rejected_invalid: list[str] = []

    for idx, raw in enumerate(records):
        clean, err = _sanitize_record(raw, schema, include_pending)
        if err:
            rejected_invalid.append(f"record[{idx}]: {err}")
            continue
        if clean is None:
            continue
        if clean["report"]["meta"]["device_class"] == "thor":
            thor.append(clean)
        else:
            other.append(clean)

    thor.sort(key=lambda r: (r["unit_alias"], r["report"].get("check", {}).get("firmware", "") if r["report"].get("check") else "", r["submitted_date"]))
    other.sort(key=lambda r: (r["unit_alias"], r["submitted_date"]))

    data_dir = out_dir / "data"
    site_dir = out_dir / "site"
    data_dir.mkdir(parents=True, exist_ok=True)
    site_dir.mkdir(parents=True, exist_ok=True)

    (data_dir / "thor-reports.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in thor),
        encoding="utf-8",
    )
    (data_dir / "other-devices.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in other),
        encoding="utf-8",
    )

    thor_rows = [_thor_csv_row(r) for r in thor]
    thor_fields = list(thor_rows[0].keys()) if thor_rows else [
        "unit_alias", "submitted_date", "updated_date", "kit_version", "firmware", "kernel",
        "selinux", "bootloader", "chip_sku", "nsp", "subset_parts", "cdsp_state", "module_crc_fit",
        "check_result", "switch_on_status", "vector_status", "lsfg_status", "lsfg_2x_ms",
        "lsfg_3x_ms", "lsfg_4x_ms", "lsfg_psnr_db", "lsfg_checksum", "tensor_status",
        "tensor_8_status", "tensor_16_status", "tensor_24_status", "tensor_32_status",
        "tensor_32_mod8_mask", "dsp_generation", "dsp_hvx_128b", "dsp_vtcm_bytes", "qnn_ok", "qnn_of",
    ] + [f"qnn_{nid}_{sfx}" for nid in NET_IDS for sfx in ("status", "ms")]
    with (data_dir / "thor-reports.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=thor_fields)
        w.writeheader()
        w.writerows(thor_rows)

    other_rows = [_other_csv_row(r) for r in other]
    other_fields = [
        "unit_alias", "submitted_date", "kit_version", "manufacturer", "model",
        "soc_manufacturer", "soc_model", "android_release", "sdk_int", "soc0_machine",
        "soc0_id", "fastrpc_cdsp_node", "libcdsprpc_listed", "dsp_answered",
        "dsp_generation", "dsp_unsigned_pd", "dsp_hvx_128b", "dsp_vtcm_bytes",
    ]
    with (data_dir / "other-devices.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=other_fields)
        w.writeheader()
        w.writerows(other_rows)

    day = generated_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    summary = build_summary(thor, other, day)
    (data_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (site_dir / "index.html").write_text(DASHBOARD_HTML, encoding="utf-8")
    # Mirror data/ under site/data/ so GitHub Pages deployed from site/ works cleanly with relative ./data/ URLs.
    site_data = site_dir / "data"
    site_data.mkdir(parents=True, exist_ok=True)
    for fname in ("thor-reports.jsonl", "thor-reports.csv", "other-devices.jsonl", "other-devices.csv", "summary.json"):
        (site_data / fname).write_bytes((data_dir / fname).read_bytes())

    return {"thor": len(thor), "other": len(other), "invalid": rejected_invalid, "summary": summary}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Validate intake export and publish public CC0 dataset artifacts.")
    ap.add_argument("export_json", type=Path, help="JSON file from GET /v1/export")
    ap.add_argument("--out", type=Path, required=True, help="Output repository root (writes data/ and site/)")
    ap.add_argument("--include-pending", action="store_true", help="Include pending records (for PR review workflows)")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any record failed validation")
    args = ap.parse_args(argv)

    data = json.loads(args.export_json.read_text(encoding="utf-8"))
    res = publish(data, args.out, include_pending=args.include_pending)
    print(f"Published: {res['thor']} Thor record(s), {res['other']} non-Thor record(s), {len(res['invalid'])} invalid skipped.")
    for msg in res["invalid"]:
        print("  INVALID:", msg, file=sys.stderr)
    return 1 if (args.strict and res["invalid"]) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
