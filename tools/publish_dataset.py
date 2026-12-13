# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate exported intake records and generate public CC0 dataset files + static GitHub Pages viewer.

    python tools/publish_dataset.py export.json --out <public-repo-dir> [--include-pending]

Reads sanitized JSON exported by intake/src/worker.js (GET /v1/export), re-validates every report
against schema/report-v1.schema.json via tools/validate_report.py, writes deterministic JSONL/CSV
datasets split into AYN Thor, Odin2 Portal, and Other Android devices, aggregates summary.json,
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

UNIT_ALIAS_RE = re.compile(r"^(thor|odin2_portal|other)-\d{4,}$")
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


def _summarize_handheld(records: list[dict[str, Any]]) -> dict[str, Any]:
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
    lsfg_varied = 0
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

    dsp_runs = 0
    dsp_gen: Counter[str] = Counter()
    dsp_hvx: Counter[str] = Counter()
    dsp_vtcm: Counter[str] = Counter()
    dsp_unsigned = 0

    for rec in records:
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
                # A checksum counts only for motion that came out the same in every repeat, or from a row without repeat
                # counts (reports up to 0.10.0 sent none when the motion varied). Motion that varied is counted apart,
                # without its first run's checksum: it is not a clean run.
                same, total = fr.get("repeats_same"), fr.get("repeats_total")
                varied = isinstance(same, int) and isinstance(total, int) and same < total
                if varied:
                    lsfg_varied += 1
                elif fr.get("motion_checksum") and ((same is None and total is None) or (same is not None and same == total)):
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

        dsp = r.get("dsp")
        if dsp and dsp.get("answered"):
            dsp_runs += 1
            if dsp.get("generation"):
                dsp_gen[str(dsp["generation"])] += 1
            if dsp.get("hvx_128b") is not None:
                dsp_hvx[str(dsp["hvx_128b"])] += 1
            if dsp.get("vtcm_page_bytes"):
                mb = int(dsp["vtcm_page_bytes"]) // (1024 * 1024)
                dsp_vtcm[f"{mb} MiB"] += 1
            if dsp.get("unsigned_pd") == 1:
                dsp_unsigned += 1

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

    return {
        "distinct_units": len({r["unit_alias"] for r in records}),
        "total_records": len(records),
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
            # only when some motion varied (absent means none did, so summaries without it stay byte-identical)
            **({"motion_varied": lsfg_varied} if lsfg_varied else {}),
        },
        "tensor": {
            "runs": tensor_runs,
            "status_counts": dict(tensor_status.most_common()),
            "by_width": {str(k): v for k, v in tensor_widths.items()},
        },
        "dsp": {
            "runs": dsp_runs,
            "by_generation": dict(dsp_gen.most_common()),
            "by_hvx_128b": dict(dsp_hvx.most_common()),
            "by_vtcm_mb": dict(dsp_vtcm.most_common()),
            "unsigned_pd_yes": dsp_unsigned,
        },
        "qnn_upscalers": {
            "runs": qnn_runs,
            "all_exact": qnn_all_ok,
            "partial": qnn_partial,
            "none_exact": qnn_none_ok,
            "by_network": qnn_summary,
        },
    }


def build_summary(
    thor_records: list[dict[str, Any]],
    other_records: list[dict[str, Any]],
    generated_date: str,
    portal_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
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
        "thor": _summarize_handheld(thor_records),
        "odin2_portal": _summarize_handheld(portal_records or []),
        "other_devices": {
            "distinct_units": len({r["unit_alias"] for r in other_records}),
            "total_records": len(other_records),
            "by_soc_model": dict(other_soc.most_common()),
            "by_hexagon_generation": dict(other_gen.most_common()),
            "unsigned_pd_yes": other_unsigned,
        },
    }


DASHBOARD_HTML = r"""<!doctype html>
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>Thor NPU Kit — Community Hardware &amp; Benchmark Dataset</title>
<style>
  :root {
    --bg: #0d1016;
    --bg-elev: #141922;
    --bg-sub: #0f131a;
    --bg-hover: #1a212d;
    --line: #232b37;
    --line-strong: #323e50;
    --text: #eef2f8;
    --text-2: #a8b3c4;
    --muted: #6e7b8e;
    --accent: #4c8bf5;
    --accent-soft: rgba(76, 139, 245, 0.14);
    --good: #4ade80;
    --good-soft: rgba(74, 222, 128, 0.12);
    --warn: #fbbf24;
    --warn-soft: rgba(251, 191, 36, 0.13);
    --bad: #f87171;
    --bad-soft: rgba(248, 113, 113, 0.13);
    --cyan: #38bdf8;
    --cyan-soft: rgba(56, 189, 248, 0.12);
    --purple: #a78bfa;
    --purple-soft: rgba(167, 139, 250, 0.13);
    --radius: 14px;
    --radius-sm: 9px;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    font: 14.5px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    color: var(--text);
    background:
      radial-gradient(900px 420px at 18% -8%, rgba(76, 139, 245, 0.14), transparent 65%),
      radial-gradient(720px 360px at 85% -12%, rgba(56, 189, 248, 0.08), transparent 60%),
      var(--bg);
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
  }
  a { color: var(--cyan); text-decoration: none; }
  a:hover { text-decoration: underline; }
  main { max-width: 1120px; margin: 0 auto; padding: 28px 18px 64px; }

  /* Header */
  .hero {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    margin-bottom: 18px;
  }
  .hero-left { flex: 1 1 540px; min-width: 0; }
  .eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--cyan);
    background: var(--cyan-soft);
    border: 1px solid rgba(56, 189, 248, 0.28);
    border-radius: 999px;
    padding: 3px 11px;
    margin-bottom: 10px;
  }
  .dot-live { width: 7px; height: 7px; border-radius: 50%; background: var(--good); box-shadow: 0 0 8px var(--good); }
  h1 { margin: 0 0 6px; font-size: clamp(1.5rem, 2.8vw, 2rem); letter-spacing: -0.02em; line-height: 1.2; }
  p.lead { margin: 0; color: var(--text-2); max-width: 68ch; font-size: 0.95rem; }
  .hero-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding-top: 4px; }
  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 8px 14px;
    border-radius: 10px;
    font-size: 0.85rem;
    font-weight: 600;
    border: 1px solid var(--line-strong);
    background: var(--bg-elev);
    color: var(--text);
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s, transform 0.1s;
    text-decoration: none;
    white-space: nowrap;
  }
  .btn:hover { background: var(--bg-hover); border-color: #465770; text-decoration: none; }
  .btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  .btn-primary:hover { background: #3b7be5; border-color: #3b7be5; }
  .btn-sm { padding: 5px 10px; font-size: 0.8rem; border-radius: 8px; }

  /* Meta & downloads strip */
  .meta-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 16px;
    padding: 10px 14px;
    border-radius: var(--radius-sm);
    background: rgba(20, 25, 34, 0.72);
    border: 1px solid var(--line);
    margin-bottom: 18px;
    font-size: 0.84rem;
    color: var(--text-2);
  }
  .meta-info { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .meta-sep { color: var(--line-strong); }
  .dl-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .dl-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 9px;
    border-radius: 7px;
    background: var(--bg-sub);
    border: 1px solid var(--line);
    color: var(--cyan);
    font-size: 0.78rem;
    font-weight: 600;
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    transition: border-color 0.15s, background 0.15s;
  }
  .dl-chip:hover { border-color: var(--cyan); background: var(--cyan-soft); text-decoration: none; }

  /* Tabs */
  .tabs {
    display: flex;
    gap: 8px;
    margin: 0 0 20px;
    flex-wrap: wrap;
    border-bottom: 1px solid var(--line);
    padding-bottom: 12px;
  }
  .tab {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    background: var(--bg-elev);
    color: var(--text-2);
    border: 1px solid var(--line);
    border-radius: 999px;
    padding: 7px 15px;
    cursor: pointer;
    font: inherit;
    font-size: 0.88rem;
    font-weight: 600;
    transition: all 0.15s;
  }
  .tab:hover { color: var(--text); border-color: var(--line-strong); background: var(--bg-hover); }
  .tab.active { background: var(--accent); color: #fff; border-color: var(--accent); }
  .tab-count {
    font-size: 0.75rem;
    padding: 1px 7px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.08);
    font-variant-numeric: tabular-nums;
  }
  .tab.active .tab-count { background: rgba(255, 255, 255, 0.22); }

  /* KPI Grid */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }
  .kpi {
    background: var(--bg-elev);
    border: 1px solid var(--line);
    border-top: 2px solid var(--accent);
    border-radius: var(--radius);
    padding: 15px 16px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .kpi.k-good { border-top-color: var(--good); }
  .kpi.k-warn { border-top-color: var(--warn); }
  .kpi.k-cyan { border-top-color: var(--cyan); }
  .kpi.k-purple { border-top-color: var(--purple); }
  .kpi-lbl { font-size: 0.78rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }
  .kpi-val { font-size: 1.65rem; font-weight: 750; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; line-height: 1.15; margin-top: 2px; }
  .kpi-sub { font-size: 0.8rem; color: var(--text-2); font-variant-numeric: tabular-nums; }

  /* Cards */
  .card {
    background: var(--bg-elev);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: 18px 20px;
    margin-bottom: 16px;
  }
  .card-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px 16px;
    margin-bottom: 12px;
  }
  .card-head h2 { margin: 0; font-size: 1.08rem; letter-spacing: -0.01em; }
  .card-sub { margin: -6px 0 14px; color: var(--text-2); font-size: 0.86rem; }
  .summary-pills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }

  /* Breakdown 2x2 subcards */
  .sub-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .sub-grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
  .sub-card {
    background: var(--bg-sub);
    border: 1px solid var(--line);
    border-radius: var(--radius-sm);
    padding: 13px 14px;
  }
  .sub-title {
    font-size: 0.76rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--muted);
    margin: 0 0 10px;
  }
  .bar-row { display: flex; flex-direction: column; gap: 4px; margin-bottom: 9px; }
  .bar-row:last-child { margin-bottom: 0; }
  .bar-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; font-size: 0.84rem; }
  .bar-key { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.81rem; color: var(--text); word-break: break-word; }
  .bar-num { font-variant-numeric: tabular-nums; white-space: nowrap; color: var(--text-2); font-size: 0.81rem; }
  .bar-track { height: 6px; border-radius: 999px; background: rgba(255, 255, 255, 0.06); overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 999px; background: var(--accent); transition: width 0.25s ease; }
  .bar-fill.good { background: var(--good); }
  .bar-fill.warn { background: var(--warn); }
  .bar-fill.bad { background: var(--bad); }
  .bar-fill.cyan { background: var(--cyan); }
  .bar-fill.purple { background: var(--purple); }

  /* Tables */
  .scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  table { width: 100%; border-collapse: collapse; font-size: 0.87rem; }
  th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--line); vertical-align: middle; }
  tbody tr:last-child td { border-bottom: none; }
  tbody tr:hover { background: rgba(255, 255, 255, 0.02); }
  th {
    color: var(--muted);
    font-size: 0.75rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    white-space: nowrap;
  }
  th.num, td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.82rem; }
  .nowrap { white-space: nowrap; }
  .zero { color: var(--muted); opacity: 0.55; }
  .sub-note { display: block; font-size: 0.75rem; color: var(--muted); font-family: system-ui, -apple-system, sans-serif; font-weight: 400; }

  /* Pills & Badges */
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 9px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    border: 1px solid var(--line-strong);
    background: var(--bg-sub);
    color: var(--text-2);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .pill.good { color: var(--good); border-color: rgba(74, 222, 128, 0.35); background: var(--good-soft); }
  .pill.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.35); background: var(--warn-soft); }
  .pill.bad { color: var(--bad); border-color: rgba(248, 113, 113, 0.35); background: var(--bad-soft); }
  .pill.cyan { color: var(--cyan); border-color: rgba(56, 189, 248, 0.35); background: var(--cyan-soft); }
  .pill.purple { color: var(--purple); border-color: rgba(167, 139, 250, 0.35); background: var(--purple-soft); }
  .tag-guard {
    display: inline-block;
    margin-left: 6px;
    padding: 1px 6px;
    border-radius: 5px;
    font-size: 0.7rem;
    font-weight: 600;
    font-family: system-ui, -apple-system, sans-serif;
    color: var(--cyan);
    background: var(--cyan-soft);
    border: 1px solid rgba(56, 189, 248, 0.25);
    vertical-align: middle;
  }

  /* Inline metric bars (LSFG budget & QNN execute) */
  .metric-bar-cell { min-width: 165px; }
  .metric-bar-top { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 4px; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .metric-bar-val { font-weight: 600; color: var(--text); }
  .metric-bar-pct { font-size: 0.75rem; color: var(--muted); }
  .budget-track { position: relative; height: 7px; border-radius: 999px; background: rgba(255, 255, 255, 0.07); overflow: hidden; }
  .budget-fill { height: 100%; border-radius: 999px; }

  /* HMX 8-slot lane heatmap */
  .slot-strip { display: inline-flex; gap: 4px; align-items: center; }
  .slot-box {
    display: inline-flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 6px;
    border: 1px solid var(--line);
    background: var(--bg-sub);
    color: var(--muted);
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    font-size: 0.72rem;
    line-height: 1.05;
    font-variant-numeric: tabular-nums;
  }
  .slot-box.hit {
    border-color: rgba(248, 113, 113, 0.55);
    background: var(--bad-soft);
    color: var(--bad);
    font-weight: 700;
  }
  .slot-box .slot-cnt { font-size: 0.62rem; opacity: 0.9; }

  /* Checksums strip */
  .checksum-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--line);
    font-size: 0.82rem;
    color: var(--text-2);
  }

  /* Filter controls */
  .filter-group { display: inline-flex; gap: 4px; background: var(--bg-sub); border: 1px solid var(--line); border-radius: 9px; padding: 3px; }
  .filter-btn {
    background: transparent;
    border: none;
    color: var(--text-2);
    padding: 4px 10px;
    border-radius: 6px;
    font: inherit;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .filter-btn:hover { color: var(--text); }
  .filter-btn.active { background: var(--bg-hover); color: var(--text); box-shadow: inset 0 0 0 1px var(--line-strong); }

  /* Search input */
  .search-input {
    background: var(--bg-sub);
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    color: var(--text);
    padding: 6px 11px;
    font: inherit;
    font-size: 0.84rem;
    min-width: 220px;
  }
  .search-input:focus { outline: none; border-color: var(--accent); }
  .search-input::placeholder { color: var(--muted); }

  /* Expandable unit detail row */
  tr.unit-detail-row:hover { background: transparent; }
  tr.unit-detail-row td { padding: 0 8px 14px; border-bottom: 1px solid var(--line); }
  .unit-drawer {
    background: var(--bg-sub);
    border: 1px solid var(--line);
    border-radius: var(--radius-sm);
    padding: 14px 16px;
  }
  .drawer-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; }
  .drawer-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
  .drawer-box { background: var(--bg-elev); border: 1px solid var(--line); border-radius: 8px; padding: 11px 13px; font-size: 0.82rem; min-width: 0; overflow: hidden; }
  .drawer-box h4 { margin: 0 0 6px; font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
  .kv-line { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; padding: 2px 0; }
  .kv-k { color: var(--text-2); flex: 0 0 auto; }
  .kv-v { color: var(--text); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.78rem; text-align: right; min-width: 0; overflow-wrap: anywhere; }

  /* Empty state */
  .empty-state {
    text-align: center;
    padding: 36px 20px;
    background: var(--bg-sub);
    border: 1px dashed var(--line-strong);
    border-radius: var(--radius-sm);
  }
  .empty-state h3 { margin: 0 0 6px; font-size: 1rem; color: var(--text); }
  .empty-state p { margin: 0 auto 14px; max-width: 54ch; color: var(--text-2); font-size: 0.88rem; }

  /* Privacy lists & Download cards */
  .check-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 7px; font-size: 0.87rem; color: var(--text-2); }
  .check-list li { display: flex; gap: 8px; align-items: flex-start; }
  .icon-good { color: var(--good); font-weight: 700; flex: 0 0 auto; }
  .icon-bad { color: var(--bad); font-weight: 700; flex: 0 0 auto; }
  .dl-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-top: 10px; }
  .dl-card {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
    border-radius: var(--radius-sm);
    background: var(--bg-sub);
    border: 1px solid var(--line);
    color: var(--text);
    transition: border-color 0.15s, background 0.15s;
  }
  .dl-card:hover { border-color: var(--cyan); background: var(--bg-hover); text-decoration: none; }
  .dl-card-name { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.84rem; font-weight: 700; color: var(--cyan); }
  .dl-card-desc { font-size: 0.78rem; color: var(--text-2); }

  footer {
    margin-top: 28px;
    padding-top: 16px;
    border-top: 1px solid var(--line);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 10px;
    font-size: 0.82rem;
    color: var(--muted);
  }
  .footer-links { display: flex; flex-wrap: wrap; gap: 14px; }
  .hidden { display: none !important; }
  .muted { color: var(--text-2); font-size: 0.87rem; }

  @media (max-width: 720px) {
    .sub-grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 640px) {
    main { padding: 18px 12px 48px; }
    .card { padding: 14px; }
    .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .kpi-val { font-size: 1.35rem; }
    .search-input { width: 100%; min-width: 0; }
    .slot-box { width: 26px; height: 26px; font-size: 0.68rem; }
  }
</style>
</head>
<body>
<main>
  <header class="hero">
    <div class="hero-left">
      <div class="eyebrow"><span class="dot-live"></span> Public CC0-1.0 Hardware Dataset</div>
      <h1>Thor NPU Kit — Community Dataset</h1>
      <p class="lead">Opt-in, anonymized compatibility &amp; Hexagon V73 NPU benchmark reports contributed by handheld owners. Every record is schema-validated and stripped of device identifiers before publication.</p>
    </div>
    <div class="hero-actions">
      <a class="btn btn-primary" href="https://github.com/daniel-h-0/thor-npu-kit/releases/latest" target="_blank" rel="noopener">Get Thor NPU Kit</a>
      <a class="btn" href="https://github.com/daniel-h-0/thor-npu-kit" target="_blank" rel="noopener">Kit Repo</a>
      <a class="btn" href="https://github.com/daniel-h-0/thor-npu-data" target="_blank" rel="noopener">Data Repo</a>
    </div>
  </header>

  <div class="meta-bar" id="meta-line">
    <div class="meta-info">Loading dataset summary...</div>
  </div>

  <nav class="tabs" role="tablist" aria-label="Dataset sections">
    <button class="tab active" id="tab-thor" role="tab" aria-selected="true" type="button">AYN Thor <span class="tab-count" id="cnt-thor">&mdash;</span></button>
    <button class="tab" id="tab-portal" role="tab" aria-selected="false" type="button">Odin2 Portal <span class="tab-count" id="cnt-portal">&mdash;</span></button>
    <button class="tab" id="tab-other" role="tab" aria-selected="false" type="button">Other Android Devices <span class="tab-count" id="cnt-other">&mdash;</span></button>
    <button class="tab" id="tab-privacy" role="tab" aria-selected="false" type="button">Privacy &amp; Methodology</button>
  </nav>

  <section id="view-thor" role="tabpanel" aria-labelledby="tab-thor">
    <div id="thor-empty"></div>
    <div id="thor-content">
      <div class="kpi-grid" id="thor-stats"></div>

      <div class="card">
        <div class="card-head">
          <h2>Compatibility &amp; Hardware Profile</h2>
          <div class="summary-pills" id="thor-compat-pills"></div>
        </div>
        <div class="sub-grid" id="thor-compat"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>LSFG 1080p Frame Generation <span class="muted" style="font-weight:500;">(HVX Vector Unit)</span></h2>
          <div class="summary-pills" id="thor-lsfg-pills"></div>
        </div>
        <p class="card-sub">NPU motion-estimation time per game frame against 120 Hz output budgets (2&times; = 60&rarr;120 fps / 16.7 ms, 3&times; = 40&rarr;120 fps / 25.0 ms, 4&times; = 30&rarr;120 fps / 33.3 ms).</p>
        <div class="scroll" id="thor-lsfg"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>HMX Tensor Unit <span class="muted" style="font-weight:500;">(Copy Convolutions &amp; Channel Mod-8 Lanes)</span></h2>
          <div class="summary-pills" id="thor-tensor-pills"></div>
        </div>
        <p class="card-sub">Checks exactness and repeat determinism across 8&ndash;32 channel copy convolutions. Highlighted slots show which <span class="mono">channel % 8</span> lane groups faulted across reported units (no exact die coordinates collected).</p>
        <div class="scroll" id="thor-tensor"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>QNN 2.52 Neural Upscalers <span class="muted" style="font-weight:500;">(540p &rarr; 1080p)</span></h2>
          <div class="summary-pills" id="thor-qnn-controls"></div>
        </div>
        <p class="card-sub">Rootless in-app Check QNN verification across 10 quantized super-resolution models. Guarded variants leave observed fault-prone channel slots idle and sit beside their raw counterparts for comparison.</p>
        <div class="scroll" id="thor-qnn"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Submitted Units Explorer</h2>
          <input class="search-input" id="thor-unit-search" type="search" placeholder="Filter by alias, firmware, SKU..." aria-label="Filter submitted AYN Thor units">
        </div>
        <p class="card-sub">Anonymized per-unit records from <span class="mono">thor-reports.jsonl</span>. Click any row to inspect full measurements or copy its sanitized JSON.</p>
        <div class="scroll" id="thor-units"></div>
      </div>
    </div>
  </section>

  <section id="view-portal" class="hidden" role="tabpanel" aria-labelledby="tab-portal">
    <div id="portal-empty"></div>
    <div id="portal-content">
      <div class="kpi-grid" id="portal-stats"></div>

      <div class="card">
        <div class="card-head">
          <h2>Compatibility &amp; Hardware Profile</h2>
          <div class="summary-pills" id="portal-compat-pills"></div>
        </div>
        <div class="sub-grid" id="portal-compat"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>LSFG 1080p Frame Generation <span class="muted" style="font-weight:500;">(HVX Vector Unit)</span></h2>
          <div class="summary-pills" id="portal-lsfg-pills"></div>
        </div>
        <p class="card-sub">NPU motion-estimation time per game frame against 120 Hz output budgets (2&times; = 60&rarr;120 fps / 16.7 ms, 3&times; = 40&rarr;120 fps / 25.0 ms, 4&times; = 30&rarr;120 fps / 33.3 ms).</p>
        <div class="scroll" id="portal-lsfg"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>HMX Tensor Unit <span class="muted" style="font-weight:500;">(Copy Convolutions &amp; Channel Mod-8 Lanes)</span></h2>
          <div class="summary-pills" id="portal-tensor-pills"></div>
        </div>
        <p class="card-sub">Checks exactness and repeat determinism across 8&ndash;32 channel copy convolutions. Highlighted slots show which <span class="mono">channel % 8</span> lane groups faulted across reported units (no exact die coordinates collected).</p>
        <div class="scroll" id="portal-tensor"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>QNN 2.52 Neural Upscalers <span class="muted" style="font-weight:500;">(540p &rarr; 1080p)</span></h2>
          <div class="summary-pills" id="portal-qnn-controls"></div>
        </div>
        <p class="card-sub">Rootless in-app Check QNN verification across 10 quantized super-resolution models. Guarded variants leave observed fault-prone channel slots idle and sit beside their raw counterparts for comparison.</p>
        <div class="scroll" id="portal-qnn"></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Submitted Units Explorer</h2>
          <input class="search-input" id="portal-unit-search" type="search" placeholder="Filter by alias, firmware, SKU..." aria-label="Filter submitted Odin2 Portal units">
        </div>
        <p class="card-sub">Anonymized per-unit records from <span class="mono">odin2-portal-reports.jsonl</span>. Click any row to inspect full measurements or copy its sanitized JSON.</p>
        <div class="scroll" id="portal-units"></div>
      </div>
    </div>
  </section>

  <section id="view-other" class="hidden" role="tabpanel" aria-labelledby="tab-other">
    <div class="kpi-grid" id="other-stats"></div>
    <div class="card">
      <div class="card-head">
        <h2>Reported Other Android Devices <span class="muted" style="font-weight:500;">(Rootless DSP Query)</span></h2>
      </div>
      <div id="other-body"></div>
    </div>
  </section>

  <section id="view-privacy" class="hidden" role="tabpanel" aria-labelledby="tab-privacy">
    <div class="sub-grid-2" style="margin-bottom:16px;">
      <div class="card" style="margin-bottom:0;">
        <div class="card-head"><h2>Included in Public Records</h2></div>
        <ul class="check-list">
          <li><span class="icon-good">&#10003;</span><span>Allow-listed hardware &amp; firmware facts (<span class="mono">report-v1</span> schema): model, SoC, chip SKU, subset flags, kernel release, SELinux/bootloader state.</span></li>
          <li><span class="icon-good">&#10003;</span><span>Check compatibility verdict and optional Switch-on status.</span></li>
          <li><span class="icon-good">&#10003;</span><span>HVX vector exactness, LSFG 1080p timings, PSNR, and 8-char CRC-32 motion checksum (verifies genuine <span class="mono">Lossless.dll</span> parity without collecting DLL metadata).</span></li>
          <li><span class="icon-good">&#10003;</span><span>Coarse HMX tensor width summary (<span class="mono">channel_mod8_mask</span>, counts, repeat stability, bit pattern).</span></li>
          <li><span class="icon-good">&#10003;</span><span>FastRPC DSP capabilities (Hexagon generation, HVX contexts, VTCM size, unsigned PD) and 10-model QNN upscaler timings/accuracy.</span></li>
        </ul>
      </div>
      <div class="card" style="margin-bottom:0;">
        <div class="card-head"><h2>Never Included</h2></div>
        <ul class="check-list">
          <li><span class="icon-bad">&#10005;</span><span>Serial numbers, IMEI, MAC addresses, accounts, Wi-Fi info, or installed app lists.</span></li>
          <li><span class="icon-bad">&#10005;</span><span>Local file paths, Android <span class="mono">/data/app/~~...</span> randomized install tokens, screenshots, raw logs, or free-text notes.</span></li>
          <li><span class="icon-bad">&#10005;</span><span>Your <span class="mono">Lossless.dll</span> binary, filename, size, or hash.</span></li>
          <li><span class="icon-bad">&#10005;</span><span>Exact HMX tensor <span class="mono">(layer, column, row)</span> die coordinates.</span></li>
          <li><span class="icon-bad">&#10005;</span><span>Raw IP addresses or deduplication hashes (the server-peppered hash stays private in D1 and is stripped before export).</span></li>
        </ul>
      </div>
    </div>

    <div class="sub-grid-2" style="margin-bottom:16px;">
      <div class="card" style="margin-bottom:0;">
        <div class="card-head"><h2>Deduplication &amp; Upsert Model</h2></div>
        <p class="muted" style="margin:0;">Submitting is strictly opt-in and shows the complete JSON preview before sending. To prevent duplicate unit counts, the app sends a separate one-way <span class="mono">SHA-256</span> of its app-scoped <span class="mono">ANDROID_ID</span>, which the intake worker re-hashes with a private server pepper. Submitting Check early and running benchmarks later updates that single row in place rather than creating a second unit. Because no personal identity is kept, published entries cannot be looked up or deleted later.</p>
      </div>
      <div class="card" style="margin-bottom:0;">
        <div class="card-head"><h2>Sample Bias &amp; Caveats</h2></div>
        <p class="muted" style="margin:0;">Volunteer submissions are self-selected and skew toward enthusiasts, rooted handhelds, and specific firmware releases. Synthetic benchmark timings measure isolated NPU execution and arithmetic determinism rather than full end-to-end game latency or thermal throttling. Rare custom firmware or kernel strings may still distinguish an unusual build.</p>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2>Download CC0-1.0 Dataset Files</h2>
        <div class="summary-pills">
          <a class="btn btn-sm" href="https://github.com/daniel-h-0/thor-npu-kit/blob/main/docs/PRIVACY.md" target="_blank" rel="noopener">Full Privacy Policy</a>
          <a class="btn btn-sm" href="https://github.com/daniel-h-0/thor-npu-kit/blob/main/schema/report-v1.schema.json" target="_blank" rel="noopener">JSON Schema v1</a>
        </div>
      </div>
      <div class="dl-grid">
        <a class="dl-card" href="./data/thor-reports.jsonl"><span class="dl-card-name">thor-reports.jsonl</span><span class="dl-card-desc">Full nested per-unit AYN Thor reports (1 JSON object per line)</span></a>
        <a class="dl-card" href="./data/thor-reports.csv"><span class="dl-card-name">thor-reports.csv</span><span class="dl-card-desc">Flat spreadsheet table of AYN Thor metrics &amp; 10 QNN models</span></a>
        <a class="dl-card" href="./data/odin2-portal-reports.jsonl"><span class="dl-card-name">odin2-portal-reports.jsonl</span><span class="dl-card-desc">Full nested per-unit AYN Odin2 Portal reports (1 JSON object per line)</span></a>
        <a class="dl-card" href="./data/odin2-portal-reports.csv"><span class="dl-card-name">odin2-portal-reports.csv</span><span class="dl-card-desc">Flat spreadsheet table of Odin2 Portal metrics &amp; 10 QNN models</span></a>
        <a class="dl-card" href="./data/summary.json"><span class="dl-card-name">summary.json</span><span class="dl-card-desc">Pre-aggregated counts, medians, ranges &amp; slot heatmaps</span></a>
        <a class="dl-card" href="./data/other-devices.jsonl"><span class="dl-card-name">other-devices.jsonl</span><span class="dl-card-desc">Rootless other Android DSP capability reports</span></a>
        <a class="dl-card" href="./data/other-devices.csv"><span class="dl-card-name">other-devices.csv</span><span class="dl-card-desc">Flat CSV of other Android SoC &amp; FastRPC answers</span></a>
      </div>
    </div>
  </section>

  <footer>
    <span>Thor NPU Kit Community Dataset &middot; Published under <strong>CC0 1.0 (Public Domain)</strong></span>
    <div class="footer-links">
      <a href="https://github.com/daniel-h-0/thor-npu-kit" target="_blank" rel="noopener">Thor NPU Kit</a>
      <a href="https://github.com/daniel-h-0/thor-npu-data" target="_blank" rel="noopener">Dataset Repository</a>
      <a href="https://github.com/daniel-h-0/thor-npu-kit/blob/main/docs/PRIVACY.md" target="_blank" rel="noopener">Privacy Policy</a>
    </div>
  </footer>
</main>
<script>
const NET_ORDER = [
  "artcnn-c4f16",
  "fsrcnnx-16-0-4-1",
  "sesr-m5",
  "sesr-m7",
  "sesr-m11",
  "quicksrnet-small",
  "quicksrnet-small-guard",
  "quicksrnet-medium",
  "quicksrnet-medium-guard",
  "quicksrnet-large"
];
const LSFG_META = {
  "2x": { label: "60 \u2192 120 fps", budget: 16.7 },
  "3x": { label: "40 \u2192 120 fps", budget: 25.0 },
  "4x": { label: "30 \u2192 120 fps", budget: 33.3 }
};

let state = {
  summary: null,
  units: { thor: [], portal: [], other: [] },
  qnnFilter: { thor: "all", portal: "all" },
  openUnit: { thor: null, portal: null },
  activeTab: "thor"
};

const HANDHELDS = {
  thor: { summaryKey: "thor", label: "AYN Thor", jsonl: "thor-reports.jsonl", csv: "thor-reports.csv" },
  portal: { summaryKey: "odin2_portal", label: "Odin2 Portal", jsonl: "odin2-portal-reports.jsonl", csv: "odin2-portal-reports.csv" }
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
}
function fmtNum(v, digits = 2) {
  return (v === null || v === undefined || Number.isNaN(Number(v))) ? "\u2014" : Number(v).toFixed(digits);
}
function fmtPrep(ms) {
  if (ms === null || ms === undefined) return "\u2014";
  const n = Number(ms);
  return n >= 1000 ? (n / 1000).toFixed(2) + " s" : Math.round(n) + " ms";
}
function pill(text, cls = "") {
  return `<span class="pill ${cls}">${esc(text)}</span>`;
}
function kpiCard(lbl, val, sub, cls = "") {
  return `<div class="kpi ${cls}"><div class="kpi-lbl">${esc(lbl)}</div><div class="kpi-val">${esc(val)}</div><div class="kpi-sub">${esc(sub)}</div></div>`;
}
function breakdownCard(title, obj, barCls = "", denom = null) {
  const entries = Object.entries(obj || {});
  const total = (denom !== null && denom > 0) ? Number(denom) : (entries.reduce((a, [, v]) => a + Number(v || 0), 0) || 1);
  if (!entries.length) {
    return `<div class="sub-card"><div class="sub-title">${esc(title)}</div><div class="muted" style="font-size:0.82rem;">None recorded yet</div></div>`;
  }
  const rows = entries.map(([k, v]) => {
    const pct = Math.min(100, Math.round((Number(v) / total) * 100));
    const fillCls = barCls || (k === "running" || k === "eligible" ? "good" : (k === "Permissive" || k === "unlocked" ? "cyan" : ""));
    return `<div class="bar-row">`
      + `<div class="bar-head"><span class="bar-key">${esc(k)}</span><span class="bar-num">${esc(v)} <span style="color:var(--muted)">(${pct}%)</span></span></div>`
      + `<div class="bar-track"><div class="bar-fill ${fillCls}" style="width:${Math.max(4, pct)}%"></div></div>`
      + `</div>`;
  }).join("");
  return `<div class="sub-card"><div class="sub-title">${esc(title)}</div>${rows}</div>`;
}
function parseJsonl(txt) {
  return txt.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).map((l) => {
    try { return JSON.parse(l); } catch { return null; }
  }).filter(Boolean);
}

function renderQnnTable(prefix) {
  const cfg = HANDHELDS[prefix];
  const t = state.summary[cfg.summaryKey] || {};
  const qnnAgg = t.qnn_upscalers || { all_exact: 0, partial: 0, by_network: {} };
  const netsMap = qnnAgg.by_network || {};
  const ordered = [
    ...NET_ORDER.filter((id) => Object.prototype.hasOwnProperty.call(netsMap, id)),
    ...Object.keys(netsMap).filter((id) => !NET_ORDER.includes(id))
  ];

  let exactModels = 0, faultModels = 0;
  for (const id of ordered) {
    const n = netsMap[id];
    if (n.ok > 0 && n.failed === 0) exactModels++;
    if (n.failed > 0) faultModels++;
  }

  const curFilter = state.qnnFilter[prefix] || "all";
  const ctrlEl = document.getElementById(prefix + "-qnn-controls");
  ctrlEl.innerHTML =
    pill(`All exact: ${qnnAgg.all_exact || 0}`, qnnAgg.all_exact ? "good" : "")
    + pill(`Partial: ${qnnAgg.partial || 0}`, qnnAgg.partial ? "warn" : "")
    + `<div class="filter-group" role="group" aria-label="Filter ${esc(cfg.label)} QNN networks">`
    + `<button type="button" class="filter-btn ${curFilter === "all" ? "active" : ""}" data-qf="all">All (${ordered.length})</button>`
    + `<button type="button" class="filter-btn ${curFilter === "exact" ? "active" : ""}" data-qf="exact">Exact (${exactModels})</button>`
    + `<button type="button" class="filter-btn ${curFilter === "fault" ? "active" : ""}" data-qf="fault">Faulted (${faultModels})</button>`
    + `</div>`;

  for (const btn of ctrlEl.querySelectorAll("[data-qf]")) {
    btn.addEventListener("click", () => { state.qnnFilter[prefix] = btn.dataset.qf; renderQnnTable(prefix); });
  }

  const maxExec = Math.max(1, ...ordered.map((id) => Number(netsMap[id].exec_median_ms || 0)));
  const filtered = ordered.filter((id) => {
    const n = netsMap[id];
    if (curFilter === "exact") return n.ok > 0 && n.failed === 0;
    if (curFilter === "fault") return n.failed > 0;
    return true;
  });

  const bodyEl = document.getElementById(prefix + "-qnn");
  if (!filtered.length) {
    bodyEl.innerHTML = `<p class="muted" style="margin:6px 0;">No networks match this filter.</p>`;
    return;
  }

  const rows = filtered.map((id) => {
    const n = netsMap[id];
    const isGuard = id.endsWith("-guard");
    let statusBadge = pill("No data");
    if (n.ok > 0 && n.failed === 0) statusBadge = pill("Exact", "good");
    else if (n.failed > 0 && n.ok === 0) statusBadge = pill(n.repeats_differ > 0 ? "Wrong \u00b7 Varied" : "Wrong", "bad");
    else if (n.ok > 0 && n.failed > 0) statusBadge = pill("Mixed", "warn");

    const execVal = n.exec_median_ms;
    const barW = execVal ? Math.max(5, Math.round((Number(execVal) / maxExec) * 100)) : 0;
    const barCls = n.failed > 0 ? "bad" : (isGuard ? "cyan" : "good");
    const execCell = execVal !== null && execVal !== undefined
      ? `<div class="metric-bar-top"><span class="metric-bar-val">${fmtNum(execVal, 2)} ms</span></div>`
        + `<div class="budget-track"><div class="budget-fill bar-fill ${barCls}" style="width:${barW}%"></div></div>`
      : `<span class="zero">\u2014</span>`;

    return `<tr>`
      + `<td class="mono nowrap">${esc(id)}${isGuard ? '<span class="tag-guard">guarded</span>' : ''}</td>`
      + `<td>${statusBadge}</td>`
      + `<td class="num">${n.ok ? `<strong style="color:var(--good)">${n.ok}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td class="num">${n.failed ? `<strong style="color:var(--bad)">${n.failed}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td class="num">${n.repeats_differ ? `<strong style="color:var(--warn)">${n.repeats_differ}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td class="metric-bar-cell">${execCell}</td>`
      + `<td class="num">${fmtPrep(n.prepare_median_ms)}</td>`
      + `<td class="num">${n.psnr_median_db !== null && n.psnr_median_db !== undefined ? fmtNum(n.psnr_median_db, 2) + " dB" : "\u2014"}</td>`
      + `</tr>`;
  }).join("");

  bodyEl.innerHTML =
    `<table><thead><tr>`
    + `<th>Network</th><th>Status</th><th class="num">Exact</th><th class="num">Wrong</th><th class="num">Varied</th>`
    + `<th>Median Execute</th><th class="num">Prepare</th><th class="num">Median PSNR</th>`
    + `</tr></thead><tbody>${rows}</tbody></table>`;
}

function renderUnitDrawer(rec) {
  const r = rec.report || {};
  const chk = r.check || {};
  const sw = r.switch_on || null;
  const st = r.selftest || {};
  const fr = st.frame || {};
  const ten = st.tensor || {};
  const dsp = r.dsp || {};
  const qnn = r.qnn_upscalers || {};
  const timings = (fr.timings || []).map((tm) => `${tm.multiplier}x: ${fmtNum(tm.mean_ms, 1)} ms (max ${fmtNum(tm.longest_ms, 1)})`).join(" \u00b7 ") || "\u2014";
  const widths = (ten.widths || []).map((w) => {
    const cls = w.status === "exact" ? "good" : "bad";
    return pill(`${w.channels}ch ${w.status}${w.repeat_status === "varied" ? " (varied)" : ""}`, cls);
  }).join(" ");
  const qnnPills = (qnn.networks || []).map((n) => pill(`${n.id}: ${fmtNum(n.exec_mean_ms, 2)} ms`, n.status === "ok" ? "good" : "bad")).join(" ");

  return `<div class="unit-drawer">`
    + `<div class="drawer-head">`
    + `<div><strong class="mono">${esc(rec.unit_alias)}</strong> <span class="muted">&middot; Submitted ${esc(rec.submitted_date)}${rec.updated_date && rec.updated_date !== rec.submitted_date ? ` &middot; Updated ${esc(rec.updated_date)}` : ""} &middot; Kit v${esc(r.meta?.kit_version || "?")} (${esc(r.meta?.kit_commit || "")})</span></div>`
    + `<button type="button" class="btn btn-sm" data-copy-unit="${esc(rec.unit_alias)}">Copy sanitized JSON</button>`
    + `</div>`
    + `<div class="drawer-grid">`
    + `<div class="drawer-box"><h4>Check &amp; Platform</h4>`
    + `<div class="kv-line"><span class="kv-k">Firmware</span><span class="kv-v">${esc(chk.firmware || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">Kernel</span><span class="kv-v">${esc(chk.kernel || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">Chip SKU</span><span class="kv-v">${esc(chk.chip_sku || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">Subset / NSP</span><span class="kv-v">${esc(chk.subset_parts || "\u2014")} / ${esc(chk.nsp || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">SELinux / Boot</span><span class="kv-v">${esc(chk.selinux || "\u2014")} / ${esc(chk.bootloader_state || "\u2014")}</span></div>`
    + (sw ? `<div class="kv-line"><span class="kv-k">Switch on</span><span class="kv-v">${esc(sw.status)}${sw.loaded_module ? " (module loaded)" : ""}</span></div>` : "")
    + `</div>`
    + `<div class="drawer-box"><h4>HVX &amp; LSFG 1080p</h4>`
    + `<div class="kv-line"><span class="kv-k">Vector unit</span><span class="kv-v">${esc(st.vector?.status || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">LSFG status</span><span class="kv-v">${esc(fr.status || "\u2014")}</span></div>`
    + `<div class="kv-line"><span class="kv-k">PSNR / Baseline</span><span class="kv-v">${fr.psnr_db != null ? fmtNum(fr.psnr_db, 1) + " dB" : "\u2014"} / ${fr.repeat_baseline_db != null ? fmtNum(fr.repeat_baseline_db, 1) + " dB" : "\u2014"}</span></div>`
    + `<div class="kv-line"><span class="kv-k">Checksum / Repeats</span><span class="kv-v">${esc(fr.motion_checksum || "\u2014")} (${fr.repeats_same ?? "\u2014"}/${fr.repeats_total ?? "\u2014"})</span></div>`
    + `<div style="margin-top:6px;color:var(--text-2);font-size:0.77rem;">${esc(timings)}</div>`
    + `</div>`
    + `<div class="drawer-box"><h4>FastRPC DSP &amp; HMX</h4>`
    + `<div class="kv-line"><span class="kv-k">Hexagon Gen</span><span class="kv-v">${esc(dsp.generation || "\u2014")} ${dsp.arch_ver ? `(0x${Number(dsp.arch_ver).toString(16)})` : ""}</span></div>`
    + `<div class="kv-line"><span class="kv-k">HVX / VTCM</span><span class="kv-v">${dsp.hvx_128b != null ? dsp.hvx_128b + "\u00d7128B" : "\u2014"} / ${dsp.vtcm_page_bytes ? Math.round(dsp.vtcm_page_bytes / 1048576) + " MiB" : "\u2014"}</span></div>`
    + `<div class="kv-line"><span class="kv-k">Unsigned PD</span><span class="kv-v">${dsp.unsigned_pd === 1 ? "yes" : (dsp.unsigned_pd === 0 ? "no" : "\u2014")}</span></div>`
    + `<div style="margin-top:7px;display:flex;flex-wrap:wrap;gap:4px;">${widths || '<span class="muted">HMX not run</span>'}</div>`
    + `</div>`
    + `</div>`
    + (qnnPills ? `<div style="margin-top:10px;"><div class="sub-title" style="margin-bottom:6px;">Check QNN 2.52 (${qnn.ok}/${qnn.of} exact)</div><div style="display:flex;flex-wrap:wrap;gap:5px;">${qnnPills}</div></div>` : "")
    + `</div>`;
}

function renderHandheldUnits(prefix) {
  const cfg = HANDHELDS[prefix];
  const allUnits = state.units[prefix] || [];
  const searchEl = document.getElementById(prefix + "-unit-search");
  const q = (searchEl ? searchEl.value : "").trim().toLowerCase();
  const list = allUnits.filter((rec) => {
    if (!q) return true;
    const r = rec.report || {};
    const hay = [rec.unit_alias, rec.submitted_date, r.meta?.kit_version, r.check?.firmware, r.check?.chip_sku, r.check?.result, r.dsp?.generation].join(" ").toLowerCase();
    return hay.includes(q);
  });

  const hostEl = document.getElementById(prefix + "-units");
  if (!allUnits.length) {
    hostEl.innerHTML = `<div class="empty-state"><h3>No ${esc(cfg.label)} units published yet</h3><p>Run Check, Self-test, Ask the DSP, or Check QNN in Thor NPU Kit and opt in on the Contribute tab to add the first unit.</p></div>`;
    return;
  }
  if (!list.length) {
    hostEl.innerHTML = `<p class="muted" style="margin:6px 0;">No units match "${esc(q)}".</p>`;
    return;
  }

  const rows = list.map((rec, idx) => {
    const r = rec.report || {};
    const chk = r.check || {};
    const st = r.selftest || {};
    const fr = st.frame || {};
    const t2 = (fr.timings || []).find((x) => x.multiplier === 2);
    const ten = st.tensor || {};
    const dsp = r.dsp || {};
    const qnn = r.qnn_upscalers || {};
    const key = `${rec.unit_alias}::${chk.firmware || idx}`;
    const isOpen = state.openUnit[prefix] === key;

    const chkPill = chk.result ? pill(chk.result, chk.result === "running" || chk.result === "eligible" ? "good" : "warn") : `<span class="zero">\u2014</span>`;
    const tenPill = ten.status ? pill(ten.status, ten.status === "exact" || ten.status === "exact_all" ? "good" : (ten.status === "fault" ? "bad" : "")) : `<span class="zero">\u2014</span>`;
    const qnnCell = qnn.of ? pill(`${qnn.ok}/${qnn.of}`, qnn.ok === qnn.of ? "good" : (qnn.ok > 0 ? "warn" : "bad")) : `<span class="zero">\u2014</span>`;

    return `<tr>`
      + `<td class="mono nowrap"><strong>${esc(rec.unit_alias)}</strong><span class="sub-note">${esc(rec.updated_date || rec.submitted_date)} &middot; v${esc(r.meta?.kit_version || "?")}</span></td>`
      + `<td class="mono">${esc(chk.firmware || "\u2014")}<span class="sub-note">${esc(chk.chip_sku || "")}</span></td>`
      + `<td>${chkPill}</td>`
      + `<td class="num">${t2 ? `<strong>${fmtNum(t2.mean_ms, 1)} ms</strong><span class="sub-note">${fr.psnr_db != null ? fmtNum(fr.psnr_db, 1) + " dB" : ""}</span>` : '<span class="zero">\u2014</span>'}</td>`
      + `<td>${tenPill}</td>`
      + `<td class="mono nowrap">${dsp.generation ? `${esc(dsp.generation)}<span class="sub-note">${dsp.hvx_128b || "?"}\u00d7128B &middot; ${dsp.vtcm_page_bytes ? Math.round(dsp.vtcm_page_bytes / 1048576) + " MiB" : "?"}</span>` : '<span class="zero">\u2014</span>'}</td>`
      + `<td>${qnnCell}</td>`
      + `<td class="num"><button type="button" class="btn btn-sm" data-toggle-unit="${esc(key)}">${isOpen ? "Hide \u25b4" : "Inspect \u25be"}</button></td>`
      + `</tr>`
      + (isOpen ? `<tr class="unit-detail-row"><td colspan="8">${renderUnitDrawer(rec)}</td></tr>` : "");
  }).join("");

  hostEl.innerHTML =
    `<table><thead><tr>`
    + `<th>Unit</th><th>Firmware &amp; SKU</th><th>Check</th><th class="num">LSFG 2&times;</th><th>HMX</th><th>DSP</th><th>QNN</th><th class="num">Details</th>`
    + `</tr></thead><tbody>${rows}</tbody></table>`;

  for (const btn of hostEl.querySelectorAll("[data-toggle-unit]")) {
    btn.addEventListener("click", () => {
      const k = btn.dataset.toggleUnit;
      state.openUnit[prefix] = state.openUnit[prefix] === k ? null : k;
      renderHandheldUnits(prefix);
    });
  }
  for (const btn of hostEl.querySelectorAll("[data-copy-unit]")) {
    btn.addEventListener("click", async () => {
      const alias = btn.dataset.copyUnit;
      const found = allUnits.find((u) => u.unit_alias === alias);
      if (!found) return;
      try {
        await navigator.clipboard.writeText(JSON.stringify(found, null, 2));
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = "Copy sanitized JSON"; }, 1600);
      } catch {
        btn.textContent = "Copy failed";
      }
    });
  }
}

function renderHandheldSection(prefix) {
  const cfg = HANDHELDS[prefix];
  const t = state.summary[cfg.summaryKey] || {
    distinct_units: 0, total_records: 0, by_check_result: {}, by_firmware: {}, by_chip_sku: {},
    by_subset_parts: {}, by_selinux: {}, by_bootloader_state: {}, vector_status: {},
    lsfg: { runs_with_dll: 0, runs_without_dll: 0, psnr_median_db: null, motion_checksums: {}, timings: {} },
    tensor: { runs: 0, status_counts: {}, by_width: {} },
    dsp: { runs: 0, by_generation: {}, by_hvx_128b: {}, by_vtcm_mb: {}, unsigned_pd_yes: 0 },
    qnn_upscalers: { runs: 0, all_exact: 0, partial: 0, none_exact: 0, by_network: {} }
  };
  const units = state.units[prefix] || [];
  const emptyEl = document.getElementById(prefix + "-empty");
  const contentEl = document.getElementById(prefix + "-content");

  if (!t.total_records) {
    contentEl.classList.add("hidden");
    const extraNote = prefix === "portal"
      ? "Odin2 Portal support landed in Thor NPU Kit v0.10.0 after community confirmation on firmware <span class=\"mono\">Odin2Portal_V1.0.0.338_20260319</span> (same <span class=\"mono\">QCS_KALAMAP-3-AC</span> / <span class=\"mono\">subset_parts=8000</span> silicon as AYN Thor). "
      : "";
    emptyEl.innerHTML = `<div class="card"><div class="empty-state">`
      + `<h3>No ${esc(cfg.label)} reports published yet</h3>`
      + `<p>${extraNote}Install Thor NPU Kit, run Check, Self-test, Ask the DSP, or Check QNN, and opt in on the <strong>Contribute</strong> tab to add the first ${esc(cfg.label)} unit.</p>`
      + `<a class="btn btn-primary" href="https://github.com/daniel-h-0/thor-npu-kit/releases/latest" target="_blank" rel="noopener">Download Thor NPU Kit</a>`
      + `</div></div>`;
    return;
  }

  emptyEl.innerHTML = "";
  contentEl.classList.remove("hidden");

  // KPI cards
  const vecExact = Number(t.vector_status?.exact_all || 0);
  const vecTotal = Object.values(t.vector_status || {}).reduce((a, b) => a + Number(b || 0), 0);
  const vecPct = vecTotal ? Math.round((vecExact / vecTotal) * 100) + "%" : "\u2014";
  const t2x = t.lsfg.timings?.["2x"] || {};
  const dsp = t.dsp || {};
  const topGen = Object.keys(dsp.by_generation || {})[0] || (units[0]?.report?.dsp?.generation) || "\u2014";
  const topHvx = Object.keys(dsp.by_hvx_128b || {})[0] || (units[0]?.report?.dsp?.hvx_128b);
  const topVtcm = Object.keys(dsp.by_vtcm_mb || {})[0] || (units[0]?.report?.dsp?.vtcm_page_bytes ? `${Math.round(units[0].report.dsp.vtcm_page_bytes / 1048576)} MiB` : null);
  const dspSub = (topHvx && topVtcm) ? `${topHvx}\u00d7 128B HVX \u00b7 ${topVtcm} VTCM` : `${dsp.runs || 0} DSP queries`;

  document.getElementById(prefix + "-stats").innerHTML =
    kpiCard(`Distinct ${cfg.label} Units`, t.distinct_units, `${t.total_records} firmware record${t.total_records === 1 ? "" : "s"}`)
    + kpiCard("HVX Vector Unit", vecPct, vecTotal ? `${vecExact}/${vecTotal} exact across all speeds` : "No self-tests yet", "k-good")
    + kpiCard("LSFG 2\u00d7 Median (1080p)", t2x.median_ms != null ? fmtNum(t2x.median_ms, 2) + " ms" : "\u2014",
        t2x.n ? `of 16.7 ms \u00b7 ${fmtNum(t.lsfg.psnr_median_db, 1)} dB PSNR` : "No LSFG runs yet", "k-cyan")
    + kpiCard("Check QNN Runs", t.qnn_upscalers.runs,
        t.qnn_upscalers.runs ? `${t.qnn_upscalers.all_exact} all-exact \u00b7 ${t.qnn_upscalers.partial} partial` : "No QNN checks yet", "k-warn")
    + kpiCard("Hexagon Compute DSP", topGen, dspSub, "k-purple");

  // Compatibility & Hardware Profile
  document.getElementById(prefix + "-compat-pills").innerHTML =
    pill(`Units: ${t.distinct_units}`, "cyan")
    + pill(`Records: ${t.total_records}`);

  const posture = {};
  for (const [k, v] of Object.entries(t.by_selinux || {})) posture[`SELinux: ${k}`] = v;
  for (const [k, v] of Object.entries(t.by_bootloader_state || {})) posture[`Bootloader: ${k}`] = v;
  if (dsp.unsigned_pd_yes) posture["Unsigned PD: yes"] = dsp.unsigned_pd_yes;

  const skuAndSubset = {};
  for (const [k, v] of Object.entries(t.by_chip_sku || {})) skuAndSubset[k] = v;
  for (const [k, v] of Object.entries(t.by_subset_parts || {})) skuAndSubset[`subset_parts=${k}`] = v;

  document.getElementById(prefix + "-compat").innerHTML =
    breakdownCard("Check Result", t.by_check_result, "", t.total_records)
    + breakdownCard("Firmware Builds", t.by_firmware, "cyan", t.total_records)
    + breakdownCard("Chip SKU & Subset Flags", skuAndSubset, "purple", t.total_records)
    + breakdownCard("Runtime Posture", posture, "good", t.total_records);

  // LSFG 1080p Frame Generation
  document.getElementById(prefix + "-lsfg-pills").innerHTML =
    pill(`With DLL: ${t.lsfg.runs_with_dll}`, t.lsfg.runs_with_dll ? "good" : "")
    + pill(`Without DLL: ${t.lsfg.runs_without_dll}`)
    + pill(`Median PSNR: ${t.lsfg.psnr_median_db != null ? fmtNum(t.lsfg.psnr_median_db, 1) + " dB" : "\u2014"}`, t.lsfg.psnr_median_db ? "cyan" : "");

  const lRows = ["2x", "3x", "4x"].map((m) => {
    const g = t.lsfg.timings[m] || {};
    const meta = LSFG_META[m];
    const hasData = g.n > 0 && g.median_ms != null;
    const pct = hasData ? Math.round((Number(g.median_ms) / meta.budget) * 100) : 0;
    const fillCls = pct <= 85 ? "good" : (pct <= 100 ? "warn" : "bad");
    const budgetBar = hasData
      ? `<div class="metric-bar-top"><span class="metric-bar-val">${fmtNum(g.median_ms, 2)} ms</span><span class="metric-bar-pct">${pct}% of budget</span></div>`
        + `<div class="budget-track"><div class="budget-fill bar-fill ${fillCls}" style="width:${Math.min(100, Math.max(4, pct))}%"></div></div>`
      : `<span class="zero">\u2014</span>`;
    const rangeStr = hasData ? `${fmtNum(g.min_ms, 1)} \u2013 ${fmtNum(g.max_ms, 1)} ms` : "\u2014";
    const fastPill = hasData
      ? pill(`${g.fast_enough} / ${g.n} (${Math.round((g.fast_enough / g.n) * 100)}%)`, g.fast_enough === g.n ? "good" : "warn")
      : `<span class="zero">\u2014</span>`;

    return `<tr>`
      + `<td class="nowrap"><strong class="mono">${m}</strong><span class="sub-note">${esc(meta.label)}</span></td>`
      + `<td class="num">${g.n || '<span class="zero">0</span>'}</td>`
      + `<td class="metric-bar-cell">${budgetBar}</td>`
      + `<td class="num">${rangeStr}</td>`
      + `<td class="num">${meta.budget.toFixed(1)} ms</td>`
      + `<td class="num">${fastPill}</td>`
      + `</tr>`;
  }).join("");

  const varied = t.lsfg.motion_varied || 0;
  const crcChips = (Object.entries(t.lsfg.motion_checksums || {}).map(([crc, cnt]) =>
    pill(`${crc} \u00b7 ${cnt} run${cnt === 1 ? "" : "s"}`, "cyan")
  ).join(" ") || (varied ? "" : `<span class="muted">None recorded yet</span>`))
    + (varied ? " " + pill(`varied between repeats \u00b7 ${varied} run${varied === 1 ? "" : "s"}`, "warn") : "");

  document.getElementById(prefix + "-lsfg").innerHTML =
    `<table><thead><tr>`
    + `<th>Mode</th><th class="num">Samples</th><th>Median NPU Time vs. 120 Hz Budget</th><th class="num">Min &ndash; Max</th><th class="num">Budget</th><th class="num">Within Budget</th>`
    + `</tr></thead><tbody>${lRows}</tbody></table>`
    + `<div class="checksum-bar"><strong>Motion Checksums (CRC-32):</strong> ${crcChips}</div>`;

  // HMX Tensor Unit
  document.getElementById(prefix + "-tensor-pills").innerHTML =
    pill(`Runs: ${t.tensor.runs}`)
    + Object.entries(t.tensor.status_counts || {}).map(([k, v]) => pill(`${k}: ${v}`, k === "exact" || k === "exact_all" ? "good" : (k === "fault" ? "bad" : "warn"))).join("");

  const wRows = ["8", "16", "24", "32"].map((ch) => {
    const w = t.tensor.by_width[ch] || {};
    const counts = w.mod8_slot_counts || [0, 0, 0, 0, 0, 0, 0, 0];
    let stBadge = pill("No data");
    if (w.exact > 0 && !w.wrong) stBadge = pill("Exact", "good");
    else if (w.wrong > 0 && !w.exact) stBadge = pill(w.repeat_varied > 0 ? "Faulted \u00b7 Varied" : "Faulted", "bad");
    else if (w.exact > 0 && w.wrong > 0) stBadge = pill("Mixed", "warn");

    const strip = `<div class="slot-strip" aria-label="Channel mod 8 fault slots">`
      + counts.map((c, idx) =>
        `<span class="slot-box ${c > 0 ? "hit" : ""}" title="channel % 8 == ${idx}: ${c} unit${c === 1 ? "" : "s"} faulted">`
        + `<span>${idx}</span>${c > 0 ? `<span class="slot-cnt">\u00d7${c}</span>` : ""}</span>`
      ).join("") + `</div>`;

    return `<tr>`
      + `<td class="mono nowrap"><strong>${ch} ch</strong></td>`
      + `<td>${stBadge}</td>`
      + `<td class="num">${w.exact ? `<strong style="color:var(--good)">${w.exact}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td class="num">${w.wrong ? `<strong style="color:var(--bad)">${w.wrong}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td class="num">${w.repeat_varied ? `<strong style="color:var(--warn)">${w.repeat_varied}</strong>` : '<span class="zero">0</span>'}</td>`
      + `<td>${strip}</td>`
      + `</tr>`;
  }).join("");

  document.getElementById(prefix + "-tensor").innerHTML =
    `<table><thead><tr>`
    + `<th>Width</th><th>Status</th><th class="num">Exact</th><th class="num">Faulted</th><th class="num">Varied</th><th>Channel % 8 Lane Slots (0&ndash;7)</th>`
    + `</tr></thead><tbody>${wRows}</tbody></table>`;

  renderQnnTable(prefix);
  renderHandheldUnits(prefix);
}

function renderMetaBar() {
  const s = state.summary;
  if (!s) return;
  const active = HANDHELDS[state.activeTab] || HANDHELDS.thor;
  document.getElementById("meta-line").innerHTML =
    `<div class="meta-info">`
    + `<span>Updated <strong>${esc(s.generated_date)}</strong></span><span class="meta-sep">&middot;</span>`
    + `<span>Schema <strong>v${esc(s.schema_version)}</strong></span><span class="meta-sep">&middot;</span>`
    + `<span>License <strong>${esc(s.license)}</strong></span>`
    + `</div>`
    + `<div class="dl-chips">`
    + `<a class="dl-chip" href="./data/${esc(active.jsonl)}">&darr; ${esc(active.jsonl)}</a>`
    + `<a class="dl-chip" href="./data/${esc(active.csv)}">&darr; ${esc(active.csv)}</a>`
    + `<a class="dl-chip" href="./data/summary.json">&darr; summary.json</a>`
    + `</div>`;
}

async function load() {
  const [sumRes, thorRes, portalRes, otherRes] = await Promise.all([
    fetch("./data/summary.json"),
    fetch("./data/thor-reports.jsonl").catch(() => null),
    fetch("./data/odin2-portal-reports.jsonl").catch(() => null),
    fetch("./data/other-devices.jsonl").catch(() => null)
  ]);
  const s = await sumRes.json();
  state.summary = s;
  state.units.thor = (thorRes && thorRes.ok) ? parseJsonl(await thorRes.text()) : [];
  state.units.portal = (portalRes && portalRes.ok) ? parseJsonl(await portalRes.text()) : [];
  state.units.other = (otherRes && otherRes.ok) ? parseJsonl(await otherRes.text()) : [];

  const t = s.thor, p = s.odin2_portal || { distinct_units: 0, total_records: 0 }, o = s.other_devices;
  document.getElementById("cnt-thor").textContent = t.distinct_units;
  document.getElementById("cnt-portal").textContent = p.distinct_units;
  document.getElementById("cnt-other").textContent = o.distinct_units;

  renderMetaBar();
  renderHandheldSection("thor");
  renderHandheldSection("portal");

  // Other Android Devices
  document.getElementById("other-stats").innerHTML =
    kpiCard("Distinct Other Devices", o.distinct_units, "Rootless arm64 Android 12+")
    + kpiCard("Total Reports", o.total_records, "Device + FastRPC DSP facts", "k-cyan")
    + kpiCard("Unsigned PD Supported", o.unsigned_pd_yes, "FastRPC attribute 1 == 1", "k-good");

  if (!o.total_records) {
    document.getElementById("other-body").innerHTML =
      `<div class="empty-state">`
      + `<h3>No other Android reports yet</h3>`
      + `<p>Any arm64 Android 12+ phone or handheld can contribute rootless FastRPC &amp; Hexagon DSP capability facts without root access. Open Thor NPU Kit &rarr; <strong>This device</strong> &rarr; <strong>Ask the DSP</strong>, then opt in on the <strong>Contribute</strong> tab.</p>`
      + `<a class="btn btn-primary" href="https://github.com/daniel-h-0/thor-npu-kit/releases/latest" target="_blank" rel="noopener">Download Thor NPU Kit</a>`
      + `</div>`;
  } else {
    const oRows = state.units.other.map((rec) => {
      const r = rec.report || {};
      const d = r.device || {};
      const dspO = r.dsp || {};
      return `<tr>`
        + `<td class="mono nowrap"><strong>${esc(rec.unit_alias)}</strong><span class="sub-note">${esc(rec.submitted_date)}</span></td>`
        + `<td>${esc(d.manufacturer)} ${esc(d.model)}<span class="sub-note">Android ${esc(d.android_release)} (API ${esc(d.sdk_int)})</span></td>`
        + `<td class="mono">${esc(d.soc_model || d.soc0?.machine || "\u2014")}</td>`
        + `<td class="mono">${esc(dspO.generation || "\u2014")}</td>`
        + `<td>${dspO.unsigned_pd === 1 ? pill("Yes", "good") : (dspO.unsigned_pd === 0 ? pill("No", "warn") : '<span class="zero">\u2014</span>')}</td>`
        + `<td class="num">${dspO.hvx_128b != null ? dspO.hvx_128b + "\u00d7128B" : "\u2014"}</td>`
        + `<td class="num">${dspO.vtcm_page_bytes ? Math.round(dspO.vtcm_page_bytes / 1048576) + " MiB" : "\u2014"}</td>`
        + `</tr>`;
    }).join("");
    document.getElementById("other-body").innerHTML =
      `<div class="sub-grid-2" style="margin-bottom:16px;">`
      + breakdownCard("SoC Models", o.by_soc_model, "cyan")
      + breakdownCard("Hexagon Generations", o.by_hexagon_generation, "purple")
      + `</div>`
      + (oRows ? `<div class="scroll"><table><thead><tr><th>Unit</th><th>Device</th><th>SoC</th><th>Hexagon</th><th>Unsigned PD</th><th class="num">HVX</th><th class="num">VTCM</th></tr></thead><tbody>${oRows}</tbody></table></div>` : "");
  }
}

document.getElementById("thor-unit-search").addEventListener("input", () => renderHandheldUnits("thor"));
document.getElementById("portal-unit-search").addEventListener("input", () => renderHandheldUnits("portal"));
for (const name of ["thor", "portal", "other", "privacy"]) {
  document.getElementById("tab-" + name).addEventListener("click", () => {
    state.activeTab = name;
    for (const n of ["thor", "portal", "other", "privacy"]) {
      const btn = document.getElementById("tab-" + n);
      const active = n === name;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
      document.getElementById("view-" + n).classList.toggle("hidden", !active);
    }
    renderMetaBar();
  });
}
load().catch((e) => {
  document.getElementById("meta-line").innerHTML = `<div class="meta-info" style="color:var(--bad)">Failed to load dataset summary: ${esc(e)}</div>`;
});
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
    portal: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    rejected_invalid: list[str] = []

    for idx, raw in enumerate(records):
        clean, err = _sanitize_record(raw, schema, include_pending)
        if err:
            rejected_invalid.append(f"record[{idx}]: {err}")
            continue
        if clean is None:
            continue
        dc = clean["report"]["meta"]["device_class"]
        if dc == "thor":
            thor.append(clean)
        elif dc == "odin2_portal":
            portal.append(clean)
        else:
            other.append(clean)

    def _handheld_sort_key(r: dict[str, Any]) -> tuple[str, str, str]:
        return (r["unit_alias"], r["report"].get("check", {}).get("firmware", "") if r["report"].get("check") else "", r["submitted_date"])

    thor.sort(key=_handheld_sort_key)
    portal.sort(key=_handheld_sort_key)
    other.sort(key=lambda r: (r["unit_alias"], r["submitted_date"]))

    data_dir = out_dir / "data"
    site_dir = out_dir / "site"
    data_dir.mkdir(parents=True, exist_ok=True)
    site_dir.mkdir(parents=True, exist_ok=True)

    (data_dir / "thor-reports.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in thor),
        encoding="utf-8",
    )
    (data_dir / "odin2-portal-reports.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in portal),
        encoding="utf-8",
    )
    (data_dir / "other-devices.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in other),
        encoding="utf-8",
    )

    handheld_fields = [
        "unit_alias", "submitted_date", "updated_date", "kit_version", "firmware", "kernel",
        "selinux", "bootloader", "chip_sku", "nsp", "subset_parts", "cdsp_state", "module_crc_fit",
        "check_result", "switch_on_status", "vector_status", "lsfg_status", "lsfg_2x_ms",
        "lsfg_3x_ms", "lsfg_4x_ms", "lsfg_psnr_db", "lsfg_checksum", "tensor_status",
        "tensor_8_status", "tensor_16_status", "tensor_24_status", "tensor_32_status",
        "tensor_32_mod8_mask", "dsp_generation", "dsp_hvx_128b", "dsp_vtcm_bytes", "qnn_ok", "qnn_of",
    ] + [f"qnn_{nid}_{sfx}" for nid in NET_IDS for sfx in ("status", "ms")]

    for fname, recs in (("thor-reports.csv", thor), ("odin2-portal-reports.csv", portal)):
        rows = [_thor_csv_row(r) for r in recs]
        with (data_dir / fname).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=handheld_fields)
            w.writeheader()
            w.writerows(rows)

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
    summary = build_summary(thor, other, day, portal_records=portal)
    (data_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (site_dir / "index.html").write_text(DASHBOARD_HTML, encoding="utf-8")
    # Mirror data/ under site/data/ so GitHub Pages deployed from site/ works cleanly with relative ./data/ URLs.
    site_data = site_dir / "data"
    site_data.mkdir(parents=True, exist_ok=True)
    for fname in (
        "thor-reports.jsonl",
        "thor-reports.csv",
        "odin2-portal-reports.jsonl",
        "odin2-portal-reports.csv",
        "other-devices.jsonl",
        "other-devices.csv",
        "summary.json",
    ):
        (site_data / fname).write_bytes((data_dir / fname).read_bytes())

    return {"thor": len(thor), "odin2_portal": len(portal), "other": len(other), "invalid": rejected_invalid, "summary": summary}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Validate intake export and publish public CC0 dataset artifacts.")
    ap.add_argument("export_json", type=Path, help="JSON file from GET /v1/export")
    ap.add_argument("--out", type=Path, required=True, help="Output repository root (writes data/ and site/)")
    ap.add_argument("--include-pending", action="store_true", help="Include pending records (for PR review workflows)")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any record failed validation")
    args = ap.parse_args(argv)

    data = json.loads(args.export_json.read_text(encoding="utf-8"))
    res = publish(data, args.out, include_pending=args.include_pending)
    print(
        f"Published: {res['thor']} Thor record(s), {res['odin2_portal']} Odin2 Portal record(s), "
        f"{res['other']} other record(s), {len(res['invalid'])} invalid skipped."
    )
    for msg in res["invalid"]:
        print("  INVALID:", msg, file=sys.stderr)
    return 1 if (args.strict and res["invalid"]) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
