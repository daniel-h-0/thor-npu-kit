<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Compatibility Reports

> [!TIP]
> **Looking for live community results?** Browse the **[Community Dataset Dashboard](https://daniel-h-0.github.io/thor-npu-data/)** and **[CC0-1.0 dataset repository](https://github.com/daniel-h-0/thor-npu-data)** for up-to-date compatibility, LSFG 1080p, HMX lane heatmap, DSP, and 10-model QNN benchmark reports submitted through the app's **Contribute** tab.

The table below archives the **initial lab bring-up runs** (Check schemas 1–4 on Unit A / `thor-0001`) plus instructions for recording manual standalone `thor-npu-check.txt` submissions.

- **Stock disabled NPU state** (boot chain writes `status = "no"`): Runs **01**, **03**, and **05**. In all three cases, runtime activation succeeded and the self-test passed afterward.
- **Modified boot image** (NPU already enabled): Runs **02** and **04**.
- **Raw fixture reports:** [Run 03](../app/test/fixtures/check-report.txt) · [Run 04](../app/test/fixtures/check-report-4-running.txt) · [Run 05](../app/test/fixtures/check-report-4-eligible.txt)

## Initial lab bring-up runs

| Run | Unit | Check | Firmware | Kernel | Chip | NSP / Subset | NPU Entry | cDSP | CRCs | SELinux | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01 | A | 1 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, rev 2.0 | `0x1`, `8000` | `remoteproc-cdsp`: no | — | — | Permissive | switched off, the unlock is made for it |
| 02 | A | 2 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, rev 2.0 | `0x1`, `8000` | `remoteproc_cdsp`: ok | — | yes | Permissive | on already |
| 03 | A | 3 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, rev 2.0 | `0x1`, `8000` | `remoteproc-cdsp`: no | — | yes | Permissive | switched off, the unlock is made for it |
| 04 | A | 4 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, rev 2.0 | `0x1`, `8000` | `remoteproc_cdsp`: ok | running | yes | Permissive | `running` |
| 05 | A | 4 | 1.0.0.377 (2026-02-06) | 5.15.123-android13-8 | QCS_KALAMAP-3-AC, rev 2.0 | `0x1`, `8000` | `remoteproc-cdsp`: no | absent | yes | Permissive | `eligible` |

*How to read the columns:*
- **Check:** Report schema version. Check 4+ emits structured `cDSP` state and `RESULT` values (`eligible`, `offline`, `running`, `blocked`, `unknown`, or one-line `not-thor` off an AYN Thor or Odin2 Portal). Only `eligible` and `offline` allow Switch on.
- **CRCs:** Whether the kernel symbol checksums compiled into `thor_npu.ko` match the vendor modules on that firmware.
- **Unit count:** Always count distinct physical handhelds, not repeat runs.

## Adding a manual standalone report (maintainers)

For automated in-app opt-in submissions (including HVX, LSFG, HMX, DSP, and 10-model QNN benchmarks), reports flow through the Cloudflare Worker intake ([intake/README.md](../intake/README.md)) and [tools/publish_dataset.py](../tools/publish_dataset.py) into [daniel-h-0/thor-npu-data](https://github.com/daniel-h-0/thor-npu-data) ([Privacy Policy](PRIVACY.md)).

To record a manual standalone `thor-npu-check.txt` file here:

1. With the volunteer's consent, generate a sanitized Markdown row locally (keep the original text file outside Git):
   ```sh
   python tools/report_row.py thor-npu-check.txt
   ```
2. Inspect the generated row for unexpected text or personal data, and replace both `pending` placeholders with the next run number and an anonymous unit alias.

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Run the compatibility check](VOLUNTEERS.md) · [How the kit works](FINDINGS.md) · [← Back to Thor NPU Kit](../README.md)
