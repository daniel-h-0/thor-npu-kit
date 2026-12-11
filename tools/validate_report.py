# SPDX-License-Identifier: GPL-3.0-or-later
"""Strict validator, privacy scanner, and canonicalizer for Thor NPU Kit v1 hardware reports.

Uses only the Python standard library (zero external dependencies) so it runs identically in CI,
maintainer tooling, and dataset publication pipelines.

    python tools/validate_report.py report.json [more.json ...]
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "report-v1.schema.json"
MAX_REPORT_BYTES = 16384

# Privacy tripwires that must never appear in any string value of a valid report.
FORBIDDEN_SUBSTRINGS = (
    "/data/app/",
    "/data/user/",
    "/data/media/",
    "/data/local/",
    "/sdcard/",
    "/storage/",
    "/home/",
    "/users/",
    "c:\\",
    "~~",
    "lossless.dll",
    "android_id",
    "serialno",
    "pserverbinder",
)

# Section bitmask bits used by both the intake worker and export/dedup tooling.
BIT_CHECK = 1 << 0
BIT_SWITCH_ON = 1 << 1
BIT_SELFTEST_VECTOR = 1 << 2
BIT_SELFTEST_FRAME = 1 << 3
BIT_SELFTEST_TENSOR = 1 << 4
BIT_DSP = 1 << 5
BIT_QNN = 1 << 6


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) and math.isfinite(float(v))


def _check_privacy_string(value: str, path: str, errors: list[str]) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        errors.append(f"{path}: contains control characters")
    if "@" in value and not path.endswith(".node"):
        errors.append(f"{path}: '@' is forbidden outside DT node address")
    low = value.lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in low:
            errors.append(f"{path}: forbidden privacy/path substring {bad!r}")


def _validate_node(value: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    if "const" in schema:
        if value != schema["const"] or type(value) is not type(schema["const"]):
            errors.append(f"{path}: expected constant {schema['const']!r}")
        return

    if "enum" in schema:
        # Careful: in Python True == 1 and False == 0, so match exact type for non-None values.
        matched = any(
            (value is None and e is None) or (type(value) is type(e) and value == e)
            for e in schema["enum"]
        )
        if not matched:
            errors.append(f"{path}: value {value!r} not in allowed enum")
        return

    expected = schema.get("type")
    if expected is not None:
        types = [expected] if isinstance(expected, str) else list(expected)
        ok_type = False
        for t in types:
            if t == "null" and value is None:
                ok_type = True
            elif t == "boolean" and isinstance(value, bool):
                ok_type = True
            elif t == "integer" and _is_int(value):
                ok_type = True
            elif t == "number" and _is_num(value):
                ok_type = True
            elif t == "string" and isinstance(value, str):
                ok_type = True
            elif t == "array" and isinstance(value, list):
                ok_type = True
            elif t == "object" and isinstance(value, dict):
                ok_type = True
        if not ok_type:
            errors.append(f"{path}: expected type {expected}, got {type(value).__name__}")
            return

    if value is None:
        return

    if isinstance(value, str):
        _check_privacy_string(value, path, errors)
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength {schema['maxLength']}")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            errors.append(f"{path}: does not match pattern {schema['pattern']!r}")
    elif _is_num(value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} > maximum {schema['maximum']}")
    elif isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems {schema['maxItems']}")
        item_schema = schema.get("items")
        if item_schema:
            for idx, item in enumerate(value):
                _validate_node(item, item_schema, f"{path}[{idx}]", errors)
    elif isinstance(value, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{path}: missing required field {req!r}")
        if schema.get("additionalProperties") is False:
            for k in value:
                if k not in props:
                    errors.append(f"{path}: unexpected field {k!r}")
        for k, v in value.items():
            if k in props:
                _validate_node(v, props[k], f"{path}.{k}", errors)


def validate_report(report: Any, schema: dict[str, Any] | None = None) -> list[str]:
    """Return a list of validation/privacy errors (empty list == valid)."""
    if not isinstance(report, dict):
        return ["$: report must be a JSON object"]
    encoded = json.dumps(report, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(encoded) > MAX_REPORT_BYTES:
        return [f"$: serialized report exceeds {MAX_REPORT_BYTES} bytes ({len(encoded)})"]

    errors: list[str] = []
    _validate_node(report, schema or load_schema(), "$", errors)
    if errors:
        return errors

    # Cross-field consistency rules.
    meta = report["meta"]
    device = report["device"]
    device_class = meta["device_class"]
    is_thor = device["manufacturer"] == "AYN" and device["model"] == "AYN Thor"
    is_portal = device["manufacturer"] == "AYN" and device["model"] == "Odin2 Portal"
    if device_class == "thor" and not is_thor:
        errors.append("$.meta.device_class: 'thor' requires manufacturer='AYN' and model='AYN Thor'")
    if device_class == "odin2_portal" and not is_portal:
        errors.append("$.meta.device_class: 'odin2_portal' requires manufacturer='AYN' and model='Odin2 Portal'")
    if device_class == "other" and (is_thor or is_portal):
        expected = "thor" if is_thor else "odin2_portal"
        errors.append(f"$.meta.device_class: {device['model']} must use device_class='{expected}'")

    check = report.get("check")
    switch_on = report.get("switch_on")
    selftest = report.get("selftest")
    dsp = report.get("dsp")
    qnn = report.get("qnn_upscalers")

    if device_class == "other":
        if check is not None or switch_on is not None or selftest is not None or qnn is not None:
            errors.append("$: other-device reports may only include device and dsp sections")
    else:
        if check is None and dsp is None and selftest is None and qnn is None:
            errors.append(f"$: {device_class} report must include at least one check or benchmark section")

    if selftest is not None:
        widths = [w["channels"] for w in selftest["tensor"]["widths"]]
        if len(widths) != len(set(widths)):
            errors.append("$.selftest.tensor.widths: duplicate channel width")
        mults = [t["multiplier"] for t in selftest["frame"]["timings"]]
        if len(mults) != len(set(mults)):
            errors.append("$.selftest.frame.timings: duplicate multiplier")
        same = selftest["frame"].get("repeats_same")
        total = selftest["frame"].get("repeats_total")
        if same is not None and total is not None and same > total:
            errors.append("$.selftest.frame.repeats_same: exceeds repeats_total")

    if qnn is not None:
        if qnn["ok"] > qnn["of"]:
            errors.append("$.qnn_upscalers.ok: exceeds of")
        net_ids = [n["id"] for n in qnn["networks"]]
        if len(net_ids) != len(set(net_ids)):
            errors.append("$.qnn_upscalers.networks: duplicate network id")

    return errors


def section_mask(report: dict[str, Any]) -> int:
    """Bitmask of populated measurement sections, used for upsert-on-enrichment dedup."""
    mask = 0
    if report.get("check") is not None:
        mask |= BIT_CHECK
    sw = report.get("switch_on")
    if sw is not None and sw.get("status") in ("on", "not_on"):
        mask |= BIT_SWITCH_ON
    st = report.get("selftest")
    if st is not None:
        if st.get("vector", {}).get("status") not in (None, "not_run"):
            mask |= BIT_SELFTEST_VECTOR
        if st.get("frame", {}).get("status") in ("works", "fault", "incomplete"):
            mask |= BIT_SELFTEST_FRAME
        if st.get("tensor", {}).get("status") not in (None, "not_run"):
            mask |= BIT_SELFTEST_TENSOR
    if report.get("dsp") is not None:
        mask |= BIT_DSP
    if report.get("qnn_upscalers") is not None:
        mask |= BIT_QNN
    return mask


def firmware_key(report: dict[str, Any]) -> str:
    """Coarse firmware/OS key scoping per-device uniqueness (allows new entries across OTAs)."""
    check = report.get("check")
    if check is not None and check.get("firmware"):
        return f"{report['meta']['device_class']}:{check['firmware']}"
    dev = report["device"]
    return f"{report['meta']['device_class']}:{dev['manufacturer']}:{dev['model']}:api{dev['sdk_int']}"


def canonical_hash(report: dict[str, Any]) -> str:
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: validate_report.py <report.json> [...]", file=sys.stderr)
        return 2
    schema = load_schema()
    bad = 0
    for arg in argv:
        p = Path(arg)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"FAIL {p}: invalid JSON ({exc})", file=sys.stderr)
            bad += 1
            continue
        errs = validate_report(data, schema)
        if errs:
            bad += 1
            print(f"FAIL {p}:", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        else:
            print(f"OK   {p} (mask=0x{section_mask(data):02x}, fw={firmware_key(data)})")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
