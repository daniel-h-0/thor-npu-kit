<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Check Your Thor's Compatibility

To map how firmware versions, kernel interfaces, bootloader states, and chip binning vary across **Snapdragon 8 Gen 2** **AYN Thor** and **AYN Odin2 Portal** handhelds *(Thor Lite, Odin2, and Odin2 Mini are not supported)*, we maintain a public **[Community Dataset Dashboard](https://daniel-h-0.github.io/thor-npu-data/)** ([CC0-1.0 repository](https://github.com/daniel-h-0/thor-npu-data)).

The easiest way to run the check and optionally share results is the **[Android app](../app/README.md)** (**Check** → **Contribute**). If you prefer not to run activation from the app, this standalone shell check is **read-only**: it writes a short text report to `Download/thor-npu-check.txt` and leaves the NPU, kernel, and boot partitions untouched.

> [!NOTE]
> **How to get `thor-npu-check.sh`:**
> - **From the release APK:** Download the signed APK from **[GitHub Releases](https://github.com/daniel-h-0/thor-npu-kit/releases)** and tap **Settings → Save to Download** to export the packed scripts.
> - **From source:** [Build only the check](BUILD.md#standalone-check) in one command with Python (`python module/pack.py --check-only`).
> - Always verify any downloaded file against its published SHA-256 checksum.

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
| `not-thor` | Device is not a supported AYN handheld (`AYN Thor` or `Odin2 Portal`). The script writes nothing (not even a report) and exits with a single `RESULT: not-thor` line. |

**Every result is valuable—even `blocked` or `unknown`.** The volunteer check stops here; you do not need to enable the NPU or run the self-test.

## Checking non-Thor Qualcomm devices

The shell check deliberately refuses non-Thor devices. If you want to inspect the compute DSP on another arm64 Android 12+ phone or handheld, install the APK and open the **[This device](../app/README.md#this-device)** tab:

- Runs completely **without root** and changes nothing.
- Tap **Ask the DSP** to query Hexagon architecture, HVX vectors, VTCM size, and FastRPC support, then optionally submit on the **Contribute** tab (or tap **Share** to export a clean text summary with no serials, accounts, or network details).
- **Safety guard on AYN hardware:** Because it is unknown whether querying a switched-off cDSP can panic AYN's kernel family, **Ask the DSP** only runs on supported AYN handhelds (`AYN Thor` and `Odin2 Portal`) when the NPU is already on, and is disabled on unsupported AYN devices. Non-AYN devices whose cDSP runs normally can query freely.

## Privacy and what gets shared

Nothing is uploaded automatically. Before sharing `thor-npu-check.txt`, review the plain-text file. It includes:

- **Included:** Model, firmware/vendor build strings, kernel version, SoC/subset flags, bootloader state/slot, root-service context, SELinux mode, cDSP device-tree/firmware status, each remote processor's state and firmware name, NPU sensor count, whether the kernel functions the unlock calls are there, kernel module CRC match results, the NPU loader's state, and whether modules may be loaded.
- **Never collected:** Device serial numbers, accounts, Wi-Fi/network info, installed app lists, or personal files.

If you consent to adding an anonymous entry to the **[live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)**, use the in-app **Contribute** tab (which previews the exact anonymized JSON before you consent — see [Privacy & Dataset Policy](PRIVACY.md)), or share only `thor-npu-check.txt` (noting whether you modified the boot image). Keep `Lossless.dll`, logs, and screenshots private.

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Lab compatibility log](REPORTS.md) · [Use the Android app](../app/README.md) · [← Back to Thor NPU Kit](../README.md)
