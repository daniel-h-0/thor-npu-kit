# Reports of the check

One row per report of `thor-npu-check.sh` (test plan step 4). Save a report sent back as a text file and make its row with
`python tools/report_row.py <file>`. Only the check's own lines are read, and the row holds nothing the report did not.

What step 4 wants to know: how many firmware versions are out there, whether the unlock's module fits each of them, and whether every Thor's chip
carries the same "partly good" flags.

| Check | Firmware | Kernel | Chip | NSP, subset | NPU entry | Module fits | SELinux | Answer | Whose, when |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc-cdsp: no | not checked (check 1) | Permissive | switched off, the unlock is made for it | the project's Thor, its own pre-NPU boot image, 2026-12-05 |
| 2 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, revision 2.0 | 0x1, 8000 | remoteproc_cdsp: ok | yes | Permissive | on already | the same Thor with its NPU boot image, 2026-12-05 |
