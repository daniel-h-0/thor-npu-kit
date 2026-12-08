<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Check Your Thor's Compatibility

Before expanding support beyond the single rooted AYN Thor tested so far, we need to see how firmware versions, kernel interfaces, and chip flags vary across other **Snapdragon 8 Gen 2** Thors *(Thor Lite uses a different SoC and is not supported)*.

The standalone check is **read-only**: it inspects your system configuration, writes a short text report to `Download/thor-npu-check.txt`, and leaves the NPU, kernel, and boot partitions untouched.

> [!NOTE]
> **How to get `thor-npu-check.sh`:**
> - **From the app:** Install the release APK and tap **Settings → Save to Download** to export the packed scripts.
> - **From source:** [Build only the check](BUILD.md#standalone-check) in one command with Python (`python module/pack.py --check-only`).
> - There is no separate volunteer download portal yet—verify any copy you receive against an independently supplied SHA-256 checksum.

## Step-by-step instructions

> [!WARNING]
> **Use only the packed `thor-npu-check.sh`.** Never pick raw files from the source `scripts/` directory. AYN's **Run script as Root** menu executes files line by line as root—the packed script is specifically wrapped so only its single self-verifying launcher line executes.

1. **Verify the checksum** of `thor-npu-check.sh` against the SHA-256 published with your download or printed by `pack.py`.
2. **Copy it into `Download/`** on your primary user storage. Keep the `.sh` filename intact, and move aside any previous `thor-npu-check.txt` you want to keep.
3. **Run it from Thor settings:** open **Thor settings → Run script as Root**, choose `thor-npu-check.sh`, and confirm. Lines will scroll past and the window will close automatically—this is normal; the menu does not display the final verdict.
4. **Open the report:** in **Files → Download**, wait up to 30 seconds and open `thor-npu-check.txt`. Verify it starts with `Thor NPU check 4` and ends with both `RESULT:` and `ANSWER:`.

If no report appears, double-check that the file is directly in `Download/`, ends in `.sh`, is unedited, and matches its SHA-256. Do not change your security settings just to troubleshoot.

## Read the result

| `RESULT` | What it means |
|---|---|
| `eligible` | The NPU is disabled in the expected way and kernel interface checks pass. Runtime activation is predicted to work (not guaranteed). |
| `running` | The compute DSP is already running—no activation needed. |
| `offline` | Linux already registered the cDSP device, but it is stopped. The kit can try starting it without loading the kernel module. |
| `blocked` | A required precondition failed (e.g., **Force SELinux** is enabled or kernel symbols differ). Read `ANSWER:` and stop here. |
| `unknown` | A check could not be read reliably. Keep the report for review. |
| `not-thor` | Device is not an AYN Thor. The script writes nothing (not even a report) and exits with a single `RESULT: not-thor` line. |

**Every result is valuable—even `blocked` or `unknown`.** The volunteer check stops here; you do not need to enable the NPU or run the self-test.

## Checking non-Thor Qualcomm devices

The shell check deliberately refuses non-Thor devices. If you want to inspect the compute DSP on another arm64 Android 12+ phone or handheld, install the APK and open the **[This device](../app/README.md#this-device)** tab:

- Runs completely **without root** and changes nothing.
- Tap **Ask the DSP** to query Hexagon architecture, HVX vectors, VTCM size, and FastRPC support, then tap **Share** to export a clean text summary (no serials, accounts, or network details).
- **Safety guard on AYN hardware:** Because it is unknown whether querying a switched-off cDSP can panic AYN's kernel family, **Ask the DSP** only runs on an AYN Thor when the NPU is already on, and is disabled on other AYN devices. Non-AYN devices whose cDSP runs normally can query freely.

## Privacy and what gets shared

Nothing is uploaded automatically. Before sharing `thor-npu-check.txt`, review the plain-text file. It includes:

- **Included:** Model, firmware/vendor build strings, kernel version, SoC/subset flags, bootloader state/slot, root-service context, SELinux mode, cDSP device-tree/firmware status, each remote processor's state and firmware name, NPU sensor count, whether the kernel functions the unlock calls are there, kernel module CRC match results, the NPU loader's state, and whether modules may be loaded.
- **Never collected:** Device serial numbers, accounts, Wi-Fi/network info, installed app lists, or personal files.

If you consent to adding an anonymous row to the [compatibility table](REPORTS.md) or public CC0 dataset, either use the in-app **Contribute** tab (which previews the exact anonymized JSON before you consent — see [Privacy & Dataset Policy](PRIVACY.md)), or share only `thor-npu-check.txt` (and mention if you previously tested the same unit or modified its boot image). Keep `Lossless.dll`, logs, and screenshots private.

[View compatibility reports](REPORTS.md) · [Use the Android app](../app/README.md) · [← Back to Thor NPU Kit](../README.md)
