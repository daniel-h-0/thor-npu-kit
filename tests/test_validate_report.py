# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for schema/report-v1.schema.json and tools/validate_report.py."""
import copy
import json
import sqlite3
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import validate_report as vr  # noqa: E402


def sample_thor_report():
    return {
        "schema_version": 1,
        "meta": {
            "kit_version": "0.8.2",
            "kit_commit": "3b75e55",
            "modified_build": False,
            "qnn_bundled": True,
            "engine_revision": "d6e28e43ddac",
            "device_class": "thor",
            "source": "app",
        },
        "device": {
            "manufacturer": "AYN",
            "model": "AYN Thor",
            "soc_manufacturer": "QTI",
            "soc_model": "QCS8550",
            "board": "kalama",
            "hardware": "qcom",
            "android_release": "13",
            "sdk_int": 33,
            "soc0": {"machine": "QCS_KALAMAP", "soc_id": "603", "revision": "2.0"},
            "fastrpc_cdsp_node": "there",
            "fastrpc_adsprpc_node": "there",
            "libcdsprpc_listed": "listed",
        },
        "check": {
            "version": 4,
            "result": "eligible",
            "firmware": "Thor_V1.0.0.377_20260206_165408_user",
            "vendor_build": "qti/kalama/kalama:13/TKQ1.231222.001/Thor02061722:user/release-keys",
            "kernel": "5.15.123-android13-8",
            "selinux": "Permissive",
            "root_context": "pservice",
            "bootloader_state": "unlocked",
            "verified_boot": "orange",
            "chip_machine": "QCS_KALAMAP",
            "chip_soc_id": "603",
            "chip_revision": "2.0",
            "chip_sku": "QCS_KALAMAP-3-AC",
            "nsp": "0x1",
            "subset_parts": "8000",
            "npu_dt_nodes": [
                {"node": "remoteproc-cdsp@32300000", "compatible": "qcom,kalama-cdsp-pas", "status": "no"}
            ],
            "cdsp_state": "absent",
            "cdsp_firmware_present": True,
            "npu_thermal_sensors": 4,
            "kernel_symbols_ok": True,
            "missing_kernel_symbols": [],
            "module_crc_fit": "yes",
            "mismatched_crc_symbols": [],
            "loader_attached": False,
            "loader_start_switch": False,
            "modules_enabled": "yes",
            "other_remoteprocs": [
                {"name": "spss", "state": "attached"},
                {"name": "adsp", "state": "running"},
                {"name": "mss", "state": "offline"},
            ],
        },
        "switch_on": {"status": "on", "loaded_module": True},
        "selftest": {
            "version": 4,
            "firmware_matches_check": True,
            "vector": {
                "status": "exact_all",
                "corners": [
                    {"speed": "highest", "status": "exact", "answers": 120, "millions": 187.0},
                    {"speed": "high", "status": "exact", "answers": 120, "millions": 187.0},
                    {"speed": "normal", "status": "exact", "answers": 120, "millions": 187.0},
                ],
            },
            "frame": {
                "status": "works",
                "hvx_units": 4,
                "vtcm_mb": 8,
                "timings": [
                    {"multiplier": 2, "from_fps": 60, "to_fps": 120, "mean_ms": 11.1, "budget_ms": 16.7, "longest_ms": 12.0, "verdict": "fast_enough"},
                    {"multiplier": 3, "from_fps": 40, "to_fps": 120, "mean_ms": 19.4, "budget_ms": 25.0, "longest_ms": 20.0, "verdict": "fast_enough"},
                    {"multiplier": 4, "from_fps": 30, "to_fps": 120, "mean_ms": 27.5, "budget_ms": 33.3, "longest_ms": 28.1, "verdict": "fast_enough"},
                ],
                "psnr_db": 36.6,
                "repeat_baseline_db": 19.9,
                "picture_verdict": "good",
                "repeats_same": 25,
                "repeats_total": 25,
                "motion_checksum": "d4dfc9c6",
            },
            "tensor": {
                "status": "fault",
                "system_qnn_interface": "2.0.0",
                "system_qnn_build": "v2.0.1.220706112757_38277",
                "widths": [
                    {"channels": 8, "status": "exact", "checked_millions": 28.3},
                    {"channels": 16, "status": "exact", "checked_millions": 56.6},
                    {
                        "channels": 24,
                        "status": "wrong",
                        "checked_millions": 84.9,
                        "wrong_count": 4388,
                        "one_in": 19356,
                        "affected_places": 3,
                        "total_places": 4608,
                        "repeat_status": "unknown",
                        "channel_mod8_mask": 20,
                        "bit_pattern": "and:5,6",
                    },
                    {
                        "channels": 32,
                        "status": "wrong",
                        "checked_millions": 113.2,
                        "wrong_count": 8838,
                        "one_in": 12813,
                        "affected_places": 6,
                        "total_places": 6144,
                        "repeat_status": "varied",
                        "channel_mod8_mask": 20,
                        "bit_pattern": "and:5,6",
                    },
                ],
            },
        },
        "dsp": {
            "library_loaded": True,
            "symbol_found": True,
            "answered": True,
            "generation": "V73",
            "arch_ver": 16813171,
            "unsigned_pd": 1,
            "hvx_64b": 0,
            "hvx_128b": 4,
            "vtcm_page_bytes": 8388608,
            "vtcm_count": 1,
            "hmx_depth": 0,
            "hmx_spatial": 0,
            "async_fastrpc": 1,
            "status_notification": 1,
            "dsp_image": None,
            "domain_support": 0,
            "refused_attrs": [11, 14],
            "mean_query_ms": 0.65,
        },
        "qnn_upscalers": {
            "qnn_interface": "2.29",
            "qnn_build": "v2.52.0.261104",
            "firmware_matches_check": True,
            "ok": 1,
            "of": 2,
            "networks": [
                {
                    "id": "artcnn-c4f16",
                    "status": "ok",
                    "prepare_ms": 433.0,
                    "exec_mean_ms": 1.72,
                    "exec_longest_ms": 1.85,
                    "copy_in_ms": 0.10,
                    "copy_out_ms": 0.08,
                    "whole_run_ms": 2.10,
                    "psnr_npu_db": 36.60,
                    "psnr_ref_db": 36.60,
                    "psnr_bilinear_db": 33.12,
                    "pct_over_1_from_ref": 0.0,
                    "largest_layer_diff": 1,
                    "repeats_differ": False,
                },
                {
                    "id": "quicksrnet-small",
                    "status": "failed",
                    "prepare_ms": 380.0,
                    "exec_mean_ms": 1.04,
                    "exec_longest_ms": 1.18,
                    "copy_in_ms": 0.09,
                    "copy_out_ms": 0.07,
                    "whole_run_ms": 1.35,
                    "psnr_npu_db": 35.10,
                    "psnr_ref_db": 36.20,
                    "psnr_bilinear_db": 33.12,
                    "pct_over_1_from_ref": 0.12,
                    "largest_layer_diff": 18,
                    "repeats_differ": True,
                },
            ],
        },
    }


def sample_other_report():
    return {
        "schema_version": 1,
        "meta": {
            "kit_version": "0.8.2",
            "kit_commit": "3b75e55",
            "modified_build": False,
            "qnn_bundled": True,
            "engine_revision": "d6e28e43ddac",
            "device_class": "other",
            "source": "app",
        },
        "device": {
            "manufacturer": "samsung",
            "model": "SM-S911B",
            "soc_manufacturer": "QTI",
            "soc_model": "SM8550",
            "board": "kalama",
            "hardware": "qcom",
            "android_release": "14",
            "sdk_int": 34,
            "soc0": None,
            "fastrpc_cdsp_node": "hidden",
            "fastrpc_adsprpc_node": "not_there",
            "libcdsprpc_listed": "listed",
        },
        "dsp": {
            "library_loaded": True,
            "symbol_found": True,
            "answered": True,
            "generation": "V73",
            "arch_ver": 16813171,
            "unsigned_pd": 1,
            "hvx_64b": 0,
            "hvx_128b": 4,
            "vtcm_page_bytes": 8388608,
            "vtcm_count": 1,
            "hmx_depth": 1,
            "hmx_spatial": 1,
            "async_fastrpc": 1,
            "status_notification": 1,
            "dsp_image": 1,
            "domain_support": 1,
            "refused_attrs": [],
            "mean_query_ms": 0.41,
        },
    }


def sample_odin2_portal_report() -> dict:
    r = sample_thor_report()
    r["meta"]["device_class"] = "odin2_portal"
    r["meta"]["kit_version"] = "0.10.0"
    r["device"]["model"] = "Odin2 Portal"
    r["check"]["firmware"] = "Odin2Portal_V1.0.0.338_20260319"
    r["check"]["vendor_build"] = "qti/kalama/kalama:13/TKQ1.231222.001/Odin2Portal0319:user/release-keys"
    r["selftest"]["tensor"]["status"] = "exact"
    r["selftest"]["tensor"]["widths"] = [
        {"channels": 8, "status": "exact", "checked_millions": 28.3},
        {"channels": 16, "status": "exact", "checked_millions": 56.6},
        {"channels": 24, "status": "exact", "checked_millions": 84.9},
        {"channels": 32, "status": "exact", "checked_millions": 113.2},
    ]
    return r


class ValidateReportTest(unittest.TestCase):
    def test_valid_full_thor_report(self):
        r = sample_thor_report()
        self.assertEqual(vr.validate_report(r), [])
        self.assertEqual(
            vr.section_mask(r),
            vr.BIT_CHECK | vr.BIT_SWITCH_ON | vr.BIT_SELFTEST_VECTOR | vr.BIT_SELFTEST_FRAME
            | vr.BIT_SELFTEST_TENSOR | vr.BIT_DSP | vr.BIT_QNN,
        )
        self.assertEqual(vr.firmware_key(r), "thor:Thor_V1.0.0.377_20260206_165408_user")

    def test_valid_check_only_thor_report(self):
        r = sample_thor_report()
        for k in ("switch_on", "selftest", "dsp", "qnn_upscalers"):
            r[k] = None
        self.assertEqual(vr.validate_report(r), [])
        self.assertEqual(vr.section_mask(r), vr.BIT_CHECK)

    def test_valid_other_device_report(self):
        r = sample_other_report()
        self.assertEqual(vr.validate_report(r), [])
        self.assertEqual(vr.section_mask(r), vr.BIT_DSP)
        self.assertEqual(vr.firmware_key(r), "other:samsung:SM-S911B:api34")

    def test_valid_full_odin2_portal_report(self):
        r = sample_odin2_portal_report()
        self.assertEqual(vr.validate_report(r), [])
        self.assertEqual(vr.firmware_key(r), "odin2_portal:Odin2Portal_V1.0.0.338_20260319")
        self.assertEqual(
            vr.section_mask(r),
            vr.BIT_CHECK | vr.BIT_SWITCH_ON | vr.BIT_SELFTEST_VECTOR | vr.BIT_SELFTEST_FRAME
            | vr.BIT_SELFTEST_TENSOR | vr.BIT_DSP | vr.BIT_QNN,
        )

    def test_schema_nets_match_shipped_nets(self):
        schema = vr.load_schema()
        schema_nets = sorted(schema["properties"]["qnn_upscalers"]["properties"]["networks"]["items"]["properties"]["id"]["enum"])
        shipped = sorted(p.stem for p in (R / "demo" / "nets").glob("*.net"))
        self.assertEqual(schema_nets, shipped)

    def test_rejects_unknown_fields_and_raw_coords(self):
        r = sample_thor_report()
        r["extra_note"] = "hello"
        self.assertTrue(vr.validate_report(r))
        r2 = sample_thor_report()
        r2["selftest"]["tensor"]["widths"][2]["places"] = [{"layer": 1, "channel": 20, "col": 4, "row": 6}]
        self.assertTrue(vr.validate_report(r2))

    def test_rejects_privacy_and_path_leaks(self):
        leaks = [
            ("check", "firmware", "Thor_/data/app/~~abc==/lib"),
            ("check", "vendor_build", "qti/~~random==/release"),
            ("check", "kernel", "5.15.123-user@laptop"),
            ("qnn_upscalers", "qnn_build", "v2.52,/data/app/~~tok=="),
            ("device", "model", "AYN Thor\nINJECTED"),
        ]
        for section, key, bad_val in leaks:
            with self.subTest(section=section, key=key):
                r = sample_thor_report()
                r[section][key] = bad_val
                errs = vr.validate_report(r)
                self.assertTrue(errs, f"expected rejection for {bad_val!r}")

    def test_rejects_device_class_and_section_mismatches(self):
        r = sample_other_report()
        r["check"] = sample_thor_report()["check"]
        self.assertTrue(vr.validate_report(r))

        r2 = sample_thor_report()
        r2["meta"]["device_class"] = "other"
        self.assertTrue(vr.validate_report(r2))

        r2b = sample_thor_report()
        r2b["meta"]["device_class"] = "odin2_portal"
        self.assertTrue(vr.validate_report(r2b))

        p_bad_class = sample_odin2_portal_report()
        p_bad_class["meta"]["device_class"] = "thor"
        self.assertTrue(vr.validate_report(p_bad_class))

        p_bad_other = sample_odin2_portal_report()
        p_bad_other["meta"]["device_class"] = "other"
        for k in ("check", "switch_on", "selftest", "qnn_upscalers"):
            p_bad_other[k] = None
        self.assertTrue(vr.validate_report(p_bad_other))

        r3 = sample_thor_report()
        for k in ("check", "switch_on", "selftest", "dsp", "qnn_upscalers"):
            r3[k] = None
        self.assertTrue(vr.validate_report(r3))

    def test_d1_migration_0002_preserves_units_and_admits_odin2_portal(self):
        schema_sql = (R / "intake" / "schema.sql").read_text(encoding="utf-8")
        # Simulate pre-0002 production D1 schema with the older two-value CHECK constraint.
        old_schema = schema_sql.replace("('thor', 'odin2_portal', 'other')", "('thor', 'other')")
        migration_sql = (R / "intake" / "migrations" / "0002_odin2_portal.sql").read_text(encoding="utf-8")
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(old_schema)
        for i in range(1, 8):
            h = f"{i:064x}"
            conn.execute(
                "INSERT INTO units (dedup_hash, device_class, first_seen_date) VALUES (?, 'thor', '2026-12-09')",
                (h,),
            )
            conn.execute(
                "INSERT INTO submissions (dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash, "
                "report_json, status, submitted_date, updated_date, update_count) "
                "VALUES (?, 'thor:Thor_V1.0.0.377', 'thor', '0.9.0', 93, ?, '{}', 'approved', '2026-12-09', '2026-12-09', 0)",
                (h, h),
            )
        # Pre-migration rejects odin2_portal.
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO units (dedup_hash, device_class, first_seen_date) VALUES (?, 'odin2_portal', '2026-12-10')",
                ("a" * 64,),
            )

        # Apply migration with foreign_keys = ON.
        conn.executescript(migration_sql)
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM units").fetchone()[0], 7)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 7)
        sub_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='submissions'").fetchone()[0]
        self.assertNotIn("units_new", sub_sql)

        # Post-migration accepts odin2_portal and continues AUTOINCREMENT at 8.
        ph = "b" * 64
        conn.execute(
            "INSERT INTO units (dedup_hash, device_class, first_seen_date) VALUES (?, 'odin2_portal', '2026-12-10')",
            (ph,),
        )
        new_seq = conn.execute("SELECT unit_seq FROM units WHERE dedup_hash = ?", (ph,)).fetchone()[0]
        self.assertEqual(new_seq, 8)
        conn.execute(
            "INSERT INTO submissions (dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash, "
            "report_json, status, submitted_date, updated_date, update_count) "
            "VALUES (?, 'odin2_portal:Odin2Portal_V1.0.0.338_20260319', 'odin2_portal', '0.10.0', 93, ?, '{}', 'pending', '2026-12-10', '2026-12-10', 0)",
            (ph, ph),
        )
        # Bogus device_class is still rejected by CHECK constraint.
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO units (dedup_hash, device_class, first_seen_date) VALUES (?, 'bogus', '2026-12-10')",
                ("c" * 64,),
            )

    def test_rejects_bool_as_int_and_invalid_bounds(self):
        r = sample_thor_report()
        r["device"]["sdk_int"] = True
        self.assertTrue(vr.validate_report(r))

        r2 = sample_thor_report()
        r2["qnn_upscalers"]["ok"] = 5
        r2["qnn_upscalers"]["of"] = 2
        self.assertTrue(vr.validate_report(r2))

        r3 = sample_thor_report()
        r3["selftest"]["frame"]["motion_checksum"] = "nothex!!"
        self.assertTrue(vr.validate_report(r3))

    def test_section_mask_distinguishes_dll_skipped_from_ran(self):
        r = sample_thor_report()
        r["selftest"]["frame"]["status"] = "skipped_no_dll"
        r["selftest"]["frame"]["timings"] = []
        r["selftest"]["frame"]["motion_checksum"] = None
        self.assertEqual(vr.validate_report(r), [])
        self.assertEqual(vr.section_mask(r) & vr.BIT_SELFTEST_FRAME, 0)

    def test_schema_json_has_spdx_comment(self):
        data = json.loads(vr.SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertIn("GPL-3.0-or-later", data.get("$comment", ""))


if __name__ == "__main__":
    unittest.main()
