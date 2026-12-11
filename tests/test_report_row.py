# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/report_row.py against two real reports of the check, from the one Thor tested (2026-12-05).   python -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import report_row  # noqa: E402

FACTORY_BOOT_CHECK_1 = """Thor NPU check 1
model: AYN Thor (AYN), Android 13
firmware: Thor_V1.0.0.377_20260206_165408_user
vendor: qti/kalama/kalama:13/TKQ1.231222.001/Thor02061722:user/release-keys
kernel: 5.15.123-android13-8-gafd857749d1f
started as: 0, u:r:pservice:s0; SELinux Permissive
bootloader: unlocked, orange; slot _a
chip: QCS_KALAMAP, id 603, revision 2.0, QCS_KALAMAP-3-AC
chip's partly good blocks: nsp 0x1, subset_parts 8000
NPU entry: remoteproc-cdsp@32300000, qcom,kalama-cdsp-pas, status no
processor: 3000000.remoteproc-adsp is running, firmware adsp.mdt
NPU firmware: /vendor/firmware_mnt/image/cdsp.mdt
kernel functions the unlock calls: all there
modules may be loaded: yes

ANSWER: this Thor has a switched-off NPU, and the unlock is made for exactly this.
"""

ON_ALREADY_CHECK_2 = """Thor NPU check 2
model: AYN Thor (AYN), Android 13
firmware: Thor_V1.0.0.377_20260206_165408_user
kernel: 5.15.123-android13-8-gafd857749d1f
started as: 0, u:r:pservice:s0; SELinux Permissive
chip: QCS_KALAMAP, id 603, revision 2.0, QCS_KALAMAP-3-AC
chip's partly good blocks: nsp 0x1, subset_parts 8000
NPU entry: remoteproc_cdsp@32300000, qcom,kalama-cdsp-pas, status ok
the unlock's module fits this kernel: yes
NPU loader: not attached, start switch absent

ANSWER: this Thor's NPU is switched on already.
"""


class ReportRow(unittest.TestCase):
    def test_the_factory_boot(self):
        self.assertEqual(report_row.row(FACTORY_BOOT_CHECK_1),
                         "| pending | pending | 1 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no"
                         " | unrecorded | not checked (check 1) | Permissive | switched off, the unlock is made for it |")

    def test_check_2_with_the_npu_on(self):
        r = report_row.row(ON_ALREADY_CHECK_2)
        self.assertIn("| remoteproc_cdsp: ok | unrecorded | yes | Permissive | on already |", r)

    def test_a_report_cannot_break_the_table_or_pass_for_one(self):
        r = report_row.row(ON_ALREADY_CHECK_2.replace("status ok", "status ok | evil\x1b[2J"))
        self.assertEqual(r.count("|"), 13)
        self.assertNotIn("\x1b", r)
        with self.assertRaises(ValueError):
            report_row.row("hello\n" + ON_ALREADY_CHECK_2)

    def test_current_result_and_untrusted_content(self):
        modern = ON_ALREADY_CHECK_2.replace("check 2", "check 4").replace("ANSWER:", "cDSP state: offline\nRESULT: offline\nANSWER:")
        self.assertIn("| offline | yes | Permissive | offline |", report_row.row(modern))
        # a check 4 report from another device (2026-12-07, before app 0.6.1) is a row too, naming the device its ANSWER names
        other = modern.replace("RESULT: offline", "RESULT: not-thor").replace(
            "ANSWER: this Thor's NPU is switched on already.", "ANSWER: this is not an AYN Thor (samsung, SM-S911B): the kit changes nothing here.")
        self.assertIn("| not-thor: samsung, SM-S911B |", report_row.row(other))
        # since 0.6.1 the check's whole answer off supported models is one line, and that line is a row of its own (both legacy and 0.10.0+ wording)
        line = "RESULT: not-thor: this is not an AYN Thor (AYN, AYN Odin2): nothing was written or changed"
        self.assertTrue(report_row.row("\n" + line + "\n\n").endswith("| not-thor: AYN, AYN Odin2 |"), report_row.row(line))
        line_new = "RESULT: not-thor: this is not an AYN Thor or Odin2 Portal (AYN, Odin2 Mini): nothing was written or changed"
        self.assertTrue(report_row.row(line_new).endswith("| not-thor: AYN, Odin2 Mini |"), report_row.row(line_new))
        self.assertTrue(report_row.row(line.replace("AYN, AYN Odin2", ", ")).endswith("| not-thor: unnamed device |"))
        portal = FACTORY_BOOT_CHECK_1.replace("AYN Thor (AYN)", "Odin2 Portal (AYN)").replace(
            "Thor_V1.0.0.377_20260206_165408_user", "Odin2Portal_V1.0.0.338_20260319")
        self.assertIn("| Odin2Portal 1.0.0.338 (2026-03-19) |", report_row.row(portal))
        with self.assertRaises(ValueError):
            report_row.row(line + "\nmore")
        self.assertNotIn("[", report_row.clean("![img](https://example.org/)"))
        self.assertNotIn("<", report_row.clean("<img src=test>"))
        for text in (modern.split("ANSWER:")[0], modern + "\nRESULT: eligible"):
            with self.assertRaises(ValueError):
                report_row.row(text)

    def test_a_report_pasted_from_a_forum(self):
        pasted = "﻿\n\n" + "".join("    " + l + "\r\n" for l in ON_ALREADY_CHECK_2.splitlines())
        self.assertEqual(report_row.row(pasted), report_row.row(ON_ALREADY_CHECK_2))


if __name__ == "__main__":
    unittest.main()
