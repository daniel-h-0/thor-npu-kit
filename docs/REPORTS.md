# Compatibility reports

**One physical Thor, three recorded checks.** All three ran on 2026-12-05. Unit A was rooted. Runs 01 and 03 used the original disabled NPU entry. Run 02 used a modified boot image. [Run 03 report](../app/test/fixtures/check-report.txt)

| Run | Unit | Check | Firmware | Kernel | Chip | NSP, subset | NPU entry | cDSP | CRCs | SELinux | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01 | A | 1 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | unrecorded | not checked | Permissive | legacy match |
| 02 | A | 2 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc_cdsp: ok | unrecorded | yes | legacy on |
| 03 | A | 3 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | unrecorded | yes | legacy match |

**Check** identifies the report format. **CRCs** compares the symbol versions the module needs with those found in vendor modules. Older checks based the final verdict on the device tree. The separate cDSP state field and explicit eligibility result start with check 4. Keep historical answers separate when counting compatible units.

## Adding reports

1. With the volunteer’s consent, run `python tools/report_row.py thor-npu-check.txt` locally. Keep the original outside Git.
2. Review the output for private information and unexpected text. Replace the two `pending` cells with the next run number and an anonymous unit alias. Reuse the alias for another check on that unit.
3. Record the date and any known boot changes, then update the count of distinct units. Ask for a fresh check if a report is incomplete.

[Volunteer instructions](VOLUNTEERS.md) · [How the check works](FINDINGS.md)
