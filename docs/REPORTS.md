<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Compatibility reports

**One physical Thor, five recorded checks.** Unit A is rooted. On 2026-12-05 runs 01 and 02 were started from a PC through AYN's root service and run 03 from Thor settings; on 2026-12-06 runs 04 and 05 ran from the app. Runs 01, 03 and 05 had the NPU switched off as on a stock Thor (the boot chain's own `status no`). Runs 02 and 04 used a modified boot image that switches it on. [Run 03](../app/test/fixtures/check-report.txt) · [Run 04](../app/test/fixtures/check-report-4-running.txt) · [Run 05](../app/test/fixtures/check-report-4-eligible.txt)

| Run | Unit | Check | Firmware | Kernel | Chip | NSP, subset | NPU entry | cDSP | CRCs | SELinux | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01 | A | 1 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | unrecorded | not checked | Permissive | switched off, the unlock is made for it |
| 02 | A | 2 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc_cdsp: ok | unrecorded | yes | Permissive | on already |
| 03 | A | 3 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | unrecorded | yes | Permissive | switched off, the unlock is made for it |
| 04 | A | 4 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc_cdsp: ok | running | yes | Permissive | running |
| 05 | A | 4 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | absent | yes | Permissive | eligible |

After runs 01, 03 and 05 the NPU was switched on and the self-test passed, each time the same way the check was started.

**Check** is the report's version. **CRCs** says whether the checksums the module carries for the kernel's interface match those in the vendor's own modules. Checks 1 to 3 gave only a sentence; from check 4 on there is a cDSP state and a RESULT (`eligible`, `offline`, `running`, `blocked` or `unknown`; off the Thor the check writes no report and says `not-thor` on its one line), and only `eligible` or `offline` lets the switch-on go ahead. Count distinct units, not runs.

## Adding reports

1. With the volunteer’s consent, run `python tools/report_row.py thor-npu-check.txt` locally. Keep the original outside Git.
2. Review the output for private information and unexpected text. Replace the two `pending` cells with the next run number and an anonymous unit alias. Reuse the alias for another check on that unit.
3. Record the date and any known boot changes, then update the count of distinct units. Ask for a fresh check if a report is incomplete.

[Volunteer instructions](VOLUNTEERS.md) · [How the check works](FINDINGS.md)
