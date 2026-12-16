<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Privacy, Anonymization & Public Dataset Policy

Thor NPU Kit includes an optional **Contribute** tab that lets volunteers submit an anonymized summary of their device's compatibility check and NPU benchmark results to the public **[Community Dataset Dashboard](https://daniel-h-0.github.io/thor-npu-data/)** ([CC0-1.0 repository](https://github.com/daniel-h-0/thor-npu-data)).

**Submitting is strictly opt-in.** Nothing is uploaded automatically, nothing is sent in the background, and the app carries zero third-party analytics, crash-reporting, or advertising SDKs.

---

## Android permissions

The 0.11.1 APK declares two permissions. [The build](../app/build.ps1) verifies the exact list.

- `RECEIVE_BOOT_COMPLETED` lets the app schedule a local check if the device owner has enabled automatic activation. On supported Thor firmware it checks the current kernel log for the vendor startup timeout. It records only whether the check passed. The boot job never contacts the intake service. It keeps its own private reports, separate from the reports used for contributions.

- `INTERNET` is used **only** when you explicitly review the JSON preview, check the consent box, and tap **Submit anonymously** (or **Update submission**) on the **Contribute** tab.
- Cleartext HTTP is disabled (`android:usesCleartextTraffic="false"`), and [SubmitClient.java](../app/java/thornpu/app/SubmitClient.java) refuses any non-`https://` endpoint.
- If you prefer never to transmit over the network from the app, use **Copy JSON** or **Share JSON** instead.

---

## What IS included in a submission

Every submission is built from scratch by a strict allow-list serializer ([Submission.java](../app/java/thornpu/app/Submission.java)) matching [schema/report-v1.schema.json](../schema/report-v1.schema.json) and verified again on the server ([intake/src/validate.js](../intake/src/validate.js)) and before publication ([tools/validate_report.py](../tools/validate_report.py)). Raw text reports and logs are never uploaded.

Depending on what you have run, a report contains:

- **Kit build metadata (`meta`):** Kit version, git commit hash, whether it was a locally modified build, whether Qualcomm's QNN runtime was bundled, LSFG engine revision, and device class (`thor`, `odin2_portal`, or `other`).
- **Rootless device facts (`device`):** Manufacturer, model, SoC manufacturer/model, board, hardware, Android version & API level, `/sys/devices/soc0` chip IDs (when readable), FastRPC node visibility, and whether `libcdsprpc.so` is listed in `public.libraries.txt`.
  - *On `other` Android devices*, `Build.DISPLAY` and `Build.FINGERPRINT` are intentionally excluded so rare custom ROM strings do not enter the dataset.
- **Step 1 · Check (`check`, AYN Thor & Odin2 Portal only):** Firmware ID, vendor build string, normalized kernel release (with trailing `-g<hash>` stripped), SELinux mode, root context class (`pservice`, `magisk`, etc.), bootloader lock & verified-boot state, SoC SKU / `nsp` / `subset_parts`, cDSP device-tree node status, remoteproc states (normalized names only), `cdsp.mdt` presence, thermal sensor count, kernel symbol & module CRC fit, loader state, module-loading flag, and Check `RESULT`.
- **Step 2 · Switch on (`switch_on`, AYN Thor & Odin2 Portal only, optional):** Whether activation succeeded and whether `thor_npu.ko` was loaded.
- **Step 3 · Self-test (`selftest`, AYN Thor & Odin2 Portal only, optional):**
  - **HVX vector unit:** Exactness across tested power corners (`highest`, `high`, `normal`, `default`).
  - **LSFG 1080p frame generation (when run with your `Lossless.dll`):** HVX/VTCM answer, 2×/3×/4× mean and worst frame times vs. 120 Hz budget, PSNR dB vs. frame-repeat baseline, repeat count, and the 8-hex-character CRC-32 motion checksum of the synthetic test scene (used only to verify valid engine output against bogus DLLs).
  - **HMX tensor unit (coarse summary only):** System QNN interface/build version and per-width (`8`, `16`, `24`, `32` channels) exact/fault status, error rate (`one_in`), affected-place count, repeat determinism, bit-pair pattern if detected, and a coarse 8-bit `channel_mod8_mask` (`channel % 8` residue slots).
- **This device · Ask the DSP (`dsp`, optional, all devices):** Decoded FastRPC capability numbers (Hexagon generation, HVX contexts, VTCM size, HMX flags, unsigned PD, async FastRPC), refused attribute indexes, and mean query time.
- **This device · Check QNN (`qnn_upscalers`, AYN Thor & Odin2 Portal only, optional):** Bundled QNN interface/build version (with local library folder path stripped) and per-network metrics for the 10 shipped upscaling networks (pass/fail status, prepare ms, execute mean/max ms, copy in/out ms, whole run ms, PSNR dB, largest layer diff, and repeat determinism).

Pre-OTA Self-test or Check QNN files recorded on an older firmware version than your current Check report are automatically excluded so firmware metrics are never mixed.

---

## What is NEVER included

- Device serial numbers (`ro.serialno`), IMEI, MAC addresses, Bluetooth addresses, Google/AYN accounts, usernames, or Wi-Fi/network details.
- Installed app lists, personal files, `Lossless.dll` bytes/paths/filenames/hashes, or generated `thor-npu-test.png` screenshots.
- Local file paths or Android per-install randomized `/data/app/~~...==/` package tokens (explicitly stripped and rejected by automated privacy tests in both client and server validators).
- `boot_id`, uptime, exact submission timestamps, timezone, or locale (the server records only the UTC calendar date `YYYY-MM-DD`).
- Exact HMX tensor die/block coordinates (`layer`, `column`, `row`, per-lane error counts).
- Free-form user text fields (none exist in the schema, preventing accidental PII submission).

---

## Duplicate prevention & network metadata

To keep distinct-unit counts honest and allow updating your entry when you run more benchmarks later:

1. **One-way deduplication hash:** When you tap Submit, the app computes `SHA-256("thor-npu-kit:dedup:v1:" + ANDROID_ID)` from Android's app-signing-key-scoped `ANDROID_ID`. Raw `ANDROID_ID` is never transmitted. The intake server ([intake/src/worker.js](../intake/src/worker.js)) re-hashes that value with a server-only secret (`HMAC-SHA256`) and uses it privately in Cloudflare D1 to:
   - **Block duplicate re-submissions** (`409`) of identical results from the same device and firmware, even across Clear Data or reinstall.
   - **Update your existing row in place** when you later add newly run benchmarks (for example, submitting right after Check and later completing Self-test or Check QNN), so your handheld still counts as one physical unit.
   - **Never export any hash:** Private deduplication hashes are never included in `/v1/export` or the public dataset. Exported records receive only an opaque sequential alias (`thor-0001`, `odin2_portal-0002`, `other-0003`).
2. **Proof-of-Work & transient IP rate limiting:** Before submitting, the app solves a brief (~200 ms) SHA-256 puzzle issued by `GET /v1/challenge`. Your IP address is checked only for daily rate limiting via a daily-salted HMAC bucket that is pruned on the next UTC day; raw IP addresses are never stored in the database or published.

---

## Quarantine, CC0 license & irreversibility

- **Review before publication:** Incoming submissions land in a private quarantine queue (`status = 'pending'`) and are re-validated and reviewed before merging into **[github.com/daniel-h-0/thor-npu-data](https://github.com/daniel-h-0/thor-npu-data)** and deploying to **[daniel-h-0.github.io/thor-npu-data](https://daniel-h-0.github.io/thor-npu-data/)**.
- **Public CC0 dataset:** Published datasets (`thor-reports.jsonl`, `thor-reports.csv`, `odin2-portal-reports.jsonl`, `odin2-portal-reports.csv`, `other-devices.jsonl`, `other-devices.csv`, `summary.json`) are dedicated to the public domain under **CC0 1.0 Universal** so emulator authors, kernel developers, and handheld owners can use them freely. Public views spotlight **AYN Thor** and **Odin2 Portal** on dedicated tabs, with other Android devices listed separately.
- **Cannot be recalled later:** Because no personal identity or retrievable device identifier is published, individual entries cannot be looked up, edited externally, or deleted after they join the public dataset.
- **Hardware & custom-build caveat:** If you run a rare custom firmware/kernel build or post your device's exact benchmark results publicly elsewhere, someone comparing those details might recognize the matching row. Review the exact JSON preview in the app before consenting.

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [App Guide](../app/README.md) · [Volunteer Check Guide](VOLUNTEERS.md) · [Lab Compatibility Log](REPORTS.md) · [← Back to Thor NPU Kit](../README.md)
