# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for tools/publish_dataset.py (dataset splitting, aggregation, privacy stripping, and static site output)."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import publish_dataset as pd  # noqa: E402

try:
    from test_validate_report import sample_odin2_portal_report, sample_other_report, sample_thor_report
except ImportError:
    from tests.test_validate_report import sample_odin2_portal_report, sample_other_report, sample_thor_report


class PublishDatasetTest(unittest.TestCase):
    def test_publishes_thor_and_other_datasets_and_strips_extra_fields(self):
        thor1 = sample_thor_report()
        thor2 = sample_thor_report()
        thor2["check"]["firmware"] = "Thor_V1.0.0.410_20260501_120000_user"
        thor2["selftest"]["frame"]["timings"][0]["mean_ms"] = 11.5
        portal1 = sample_odin2_portal_report()
        other1 = sample_other_report()

        bad = sample_thor_report()
        bad["check"]["vendor_build"] = "leak/data/app/~~tok==/x"

        export = {
            "schema_version": 1,
            "records": [
                {"unit_alias": "thor-0001", "status": "approved", "submitted_date": "2026-12-08", "updated_date": "2026-12-08",
                 "dedup_hash": "SHOULD_NEVER_APPEAR", "report": thor1},
                {"unit_alias": "thor-0001", "status": "pending", "submitted_date": "2026-12-09", "updated_date": "2026-12-09",
                 "report": thor2},
                {"unit_alias": "odin2_portal-0005", "status": "approved", "submitted_date": "2026-12-10", "updated_date": "2026-12-10",
                 "report": portal1},
                {"unit_alias": "other-0002", "status": "approved", "submitted_date": "2026-12-08", "updated_date": "2026-12-08",
                 "report": other1},
                {"unit_alias": "thor-0003", "status": "rejected", "submitted_date": "2026-12-08", "updated_date": "2026-12-08",
                 "report": thor1},
                {"unit_alias": "thor-0004", "status": "approved", "submitted_date": "2026-12-08", "updated_date": "2026-12-08",
                 "report": bad},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            res = pd.publish(export, out, include_pending=True, generated_date="2026-12-10")
            self.assertEqual(res["thor"], 2)
            self.assertEqual(res["odin2_portal"], 1)
            self.assertEqual(res["other"], 1)
            self.assertEqual(len(res["invalid"]), 1)

            thor_jsonl = (out / "data" / "thor-reports.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("SHOULD_NEVER_APPEAR", thor_jsonl)
            self.assertEqual(len(thor_jsonl.strip().splitlines()), 2)

            portal_jsonl = (out / "data" / "odin2-portal-reports.jsonl").read_text(encoding="utf-8")
            self.assertEqual(len(portal_jsonl.strip().splitlines()), 1)
            self.assertIn("Odin2Portal_V1.0.0.338_20260319", portal_jsonl)

            summary = json.loads((out / "data" / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["license"], "CC0-1.0")
            self.assertEqual(summary["thor"]["distinct_units"], 1)
            self.assertEqual(summary["thor"]["total_records"], 2)
            self.assertEqual(summary["odin2_portal"]["distinct_units"], 1)
            self.assertEqual(summary["odin2_portal"]["total_records"], 1)
            self.assertEqual(summary["odin2_portal"]["by_firmware"], {"Odin2Portal_V1.0.0.338_20260319": 1})
            self.assertEqual(summary["odin2_portal"]["tensor"]["status_counts"], {"exact": 1})
            self.assertEqual(summary["thor"]["lsfg"]["timings"]["2x"]["median_ms"], 11.3)
            self.assertEqual(summary["thor"]["lsfg"]["motion_checksums"], {"d4dfc9c6": 2})
            self.assertNotIn("motion_varied", summary["thor"]["lsfg"])   # absent while no motion varied
            self.assertEqual(summary["thor"]["tensor"]["by_width"]["32"]["mod8_slot_counts"][2], 2)
            self.assertEqual(summary["thor"]["tensor"]["by_width"]["32"]["mod8_slot_counts"][4], 2)
            self.assertEqual(summary["thor"]["dsp"]["runs"], 2)
            self.assertEqual(summary["thor"]["dsp"]["by_generation"], {"V73": 2})
            self.assertEqual(summary["thor"]["dsp"]["by_vtcm_mb"], {"8 MiB": 2})
            self.assertEqual(summary["thor"]["qnn_upscalers"]["by_network"]["artcnn-c4f16"]["exec_median_ms"], 1.72)
            self.assertEqual(summary["other_devices"]["distinct_units"], 1)
            self.assertEqual(summary["other_devices"]["unsigned_pd_yes"], 1)

            with (out / "data" / "thor-reports.csv").open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["lsfg_checksum"], "d4dfc9c6")
            self.assertEqual(rows[0]["qnn_artcnn-c4f16_ms"], "1.72")

            with (out / "data" / "odin2-portal-reports.csv").open(encoding="utf-8") as fh:
                prows = list(csv.DictReader(fh))
            self.assertEqual(len(prows), 1)
            self.assertEqual(prows[0]["unit_alias"], "odin2_portal-0005")
            self.assertEqual(prows[0]["firmware"], "Odin2Portal_V1.0.0.338_20260319")

            html = (out / "site" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Submitted Units Explorer", html)
            self.assertIn("tab-portal", html)
            self.assertIn("odin2-portal-reports.jsonl", html)
            self.assertIn("slot-strip", html)
            self.assertNotIn("https://cdn.", html)
            self.assertTrue((out / "site" / "data" / "summary.json").is_file())
            self.assertTrue((out / "site" / "data" / "odin2-portal-reports.jsonl").is_file())
            self.assertTrue((out / "site" / "data" / "odin2-portal-reports.csv").is_file())

    def test_motion_checksum_counts_only_clean_runs(self):
        def thor(same, total, checksum):
            r = sample_thor_report()
            fr = r["selftest"]["frame"]
            fr["repeats_same"], fr["repeats_total"], fr["motion_checksum"] = same, total, checksum
            return r

        rows = [
            ("thor-0001", thor(25, 25, "d4dfc9c6")),      # every repeat the same: counted
            ("thor-0002", thor(20, 25, "d4dfc9c6")),      # varied: never counted, counted apart
            ("thor-0003", thor(1, 25, "0badf00d")),       # varied, another first answer
            ("thor-0004", thor(None, None, "aaaaaaaa")),  # legacy row without repeat counts: counted as before
            ("thor-0005", thor(None, None, None)),        # legacy row from motion that varied (up to 0.10.0): nothing
        ]
        export = {"schema_version": 1, "records": [
            {"unit_alias": a, "status": "approved", "submitted_date": "2026-12-13", "updated_date": "2026-12-13", "report": r}
            for a, r in rows]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            res = pd.publish(export, out, generated_date="2026-12-13")
            self.assertEqual((res["thor"], len(res["invalid"])), (5, 0))
            lsfg = json.loads((out / "data" / "summary.json").read_text(encoding="utf-8"))["thor"]["lsfg"]
            self.assertEqual(lsfg["motion_checksums"], {"d4dfc9c6": 1, "aaaaaaaa": 1})
            self.assertEqual(lsfg["motion_varied"], 2)
            self.assertEqual(lsfg["runs_with_dll"], 5)
            # the records keep what each report sent (the dashboard's unit drawer shows the checksum beside its repeats)
            with (out / "data" / "thor-reports.csv").open(encoding="utf-8") as fh:
                self.assertEqual([r["lsfg_checksum"] for r in csv.DictReader(fh)], ["d4dfc9c6", "d4dfc9c6", "0badf00d", "aaaaaaaa", ""])
            self.assertIn("varied between repeats", (out / "site" / "index.html").read_text(encoding="utf-8"))

    def test_excludes_pending_by_default(self):
        export = {
            "schema_version": 1,
            "records": [
                {"unit_alias": "thor-0001", "status": "pending", "submitted_date": "2026-12-08", "updated_date": "2026-12-08",
                 "report": sample_thor_report()},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            res = pd.publish(export, Path(tmp), include_pending=False)
            self.assertEqual((res["thor"], res["odin2_portal"], res["other"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
