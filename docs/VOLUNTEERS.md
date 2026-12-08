<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Check your Thor’s compatibility

We need to know how firmware versions and chip flags vary across Snapdragon 8 Gen 2 Thors. This check reads the device configuration and writes a report. It leaves the NPU, kernel and boot partitions alone. The Thor Lite uses a different chip and is excluded.

**Availability** — The check is currently a source build. There is no general volunteer download or submission channel yet. If you have a packed check from the project, follow the steps below. Developers can [build just the check](BUILD.md#standalone-check) with Python.

## Run the check

1. Verify the file against the SHA-256 supplied separately by the person distributing it. Use only the packed `thor-npu-check.sh`. Never pick a file from the source `scripts/` directory. AYN’s menu runs each line as root.
2. Save the file directly in the primary user’s **Download** folder. Preserve the `.sh` extension. Move any previous `thor-npu-check.txt` aside because the check replaces it.
3. Open **Thor settings → Run script as Root**, select the packed check and confirm. Lines scroll past and the window closes automatically.
4. In **Files → Download**, look for a newly written `thor-npu-check.txt`. Allow 30 seconds. Check that it starts with `Thor NPU check 4` and ends with both a `RESULT` and an `ANSWER`.

If the report is missing, check the folder, extension, file hash and modification time. Use an unedited copy. If it still fails, report which step failed when a submission channel is available. Leave your security settings as they are.

## Read the result

| Result | Meaning |
|---|---|
| `eligible` | The processor is disabled and the module checks passed. This predicts compatibility. It cannot guarantee a successful start. |
| `running` | Android reports the processor running. No activation is needed. |
| `offline` | Android has registered the processor but it is stopped. The kit can attempt a start without loading another module. |
| `blocked` | A known requirement failed. Read the reason and stop here. |
| `unknown` | The check could not verify a requirement. Keep the report for review. |
| `not-thor` | The maker and model aren't AYN's `AYN Thor`. Off the Thor the check writes no report and changes nothing: this answer is its only line of output, and the other two scripts refuse there the same way. |

**Every result is useful. The volunteer task ends here.**

## On another device

The check is for the Thor: on any other device it writes nothing, not even its report, and answers `not-thor` on one line. For other Qualcomm devices, the app's [This device](../app/README.md#this-device) tab reads the chip and asks the compute DSP what it is, without root. It runs on any arm64 device with Android 12 or later, so a report can come from a phone or another handheld as well. Tap **Ask the DSP**, then **Share**. The text holds the maker and model, the chip, the Android version and the DSP's answers. It holds no serial, account or network information.

One unknown limits that. To answer, the vendor's library and the kernel may call the compute DSP. Whether that is safe while the DSP is switched off is not known, and an app can't see the switch without root. On the Thor's kernel family a refused DSP start crashes the kernel. So the app asks the Thor only while its NPU is on, and doesn't ask other AYN devices at all: on those the tab shows the facts and says why it didn't ask. Other makers' compute DSPs normally run, and there the query is an ordinary one.

## Privacy and sharing

Nothing is sent automatically. The report includes model, firmware and vendor build strings, kernel, chip flags, bootloader state and slot, service identity, SELinux mode, processor and firmware details, sensor count and module checks. The script requests no device serial, account, network information, app list or personal file listing. Review the text before sharing, especially on custom firmware.

Share only the check report through the agreed channel if you consent to an anonymous [summary row](REPORTS.md). Mention if you previously checked the same handheld or changed its boot image. Keep your DLL, other logs and screenshots private.

[Back to the kit](../README.md)
