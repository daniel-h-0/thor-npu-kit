# Thor NPU Kit for Android

Use the app to check compatibility, start the processor for this boot and inspect saved test results. The app runs the same packed scripts as Thor settings.

**Development build 0.3.0.** The app’s Check and Self-test ran on one rooted Thor with its processor already active. App activation from off and the 0.3.0 changes still need a device test. For a compatibility report alone, use the [standalone check](../docs/VOLUNTEERS.md).

## Installation

1. Review the [device requirements and risks](../README.md#before-you-run-anything). This kit targets Snapdragon 8 Gen 2 Thors. The Thor Lite is excluded.
2. [Build the development APK](../docs/BUILD.md#development-apk) and verify its SHA-256. There is no public signing identity yet. Install only a trusted build. The development package is `thornpu.app`.
3. Transfer `app/out/thor-npu-0.3.0.apk` to the Thor. Open it in Files and follow Android’s installation prompts. Android may ask you to allow installation from that source. For updates use the same signing key. Uninstalling to change keys clears the app’s private copies and results.
4. Open **Thor NPU Kit** on the upper screen. On launch and on return, it uses AYN’s root service to read status. The app requests no Android permissions. Its privileged scripts can still read device state and change the running system.

## Controls

| Upper screen | Lower screen |
|---|---|
| Current processor state, firmware, time since restart and **Refresh** | **Steps** with Check, Switch on and Self-test |
| Live log during a step, then results or a selected report | **Settings** with Use both screens, Save to Download and About |

Turn **Use both screens** off for a single-screen **NPU** tab and **Settings** tab. Opening on the lower panel, or an ambiguous display arrangement, also uses one screen. In dual-screen mode confirmations stay on the lower panel. The file picker and reports open on the upper panel.

### 1. Check

Tap **Run → Run check**. A fresh passing result from this boot is required to activate. Review the [result meanings](../docs/VOLUNTEERS.md#read-the-result). If the processor is already running, skip to Self-test. A previous-boot result is retained for reference.

### 2. Switch on

Save your work and close games first. Read the confirmation before proceeding. Activation may wait for Android’s loader and at least two minutes of uptime. It rechecks compatibility, records the attempt, adjusts crash handling, loads a module if needed and starts the processor. A refused start can reboot the Thor.

Use **Refresh** to check the current state. The kit does not start at boot. A restart clears runtime activation, although other boot modifications can independently start the processor.

### 3. Self-test

**Run** alone checks the vector and tensor workloads. For the generated picture and motion timings, tap **Choose** and select your own `Lossless.dll` from Lossless Scaling. The app copies it into private storage. **Change** replaces that copy and **Remove** deletes it. The original stays where you selected it.

Allow about a minute. You can leave and return while the step runs. **Report** opens the text, and **Share** opens Android’s chooser. Review it before sharing. No report is uploaded automatically.

## Read the results

- **Playback** shows two synthetic scene frames and an interpolated midpoint. The NPU computed motion and the CPU blended the picture. Pause, step, change speed or hide the midpoint to compare. Tap to zoom. The reference midpoint is used for scoring. The displayed animation replays saved images.
- **Picture** uses PSNR in dB. Higher means closer to the known midpoint. The test compares that score with repeating the previous frame. Repeatability counts matching motion checksums.
- **Motion time** is per input frame. For 120 Hz output, 2× has 16.7 ms at 60 fps, 3× has 25 ms at 40 fps and 4× has 33.3 ms at 30 fps. The bar is the mean, the tick the maximum and the track the input interval. The timer excludes scene generation, input preparation, blending and presentation.
- **Tensor unit** reports each tested channel width. The grid shows the widest run with mismatches. Channels and coordinates start at zero. Red marks observed errors in an 8 × 8 pattern. The grid cannot locate a physical defect on the chip. A tensor failure can coexist with a passing LSFG result.

## Troubleshooting and removal

| Symptom | What to do |
|---|---|
| Status unavailable | Read the error and try Refresh. A missing service, restricted access and file errors have different causes. Leave security settings unchanged. |
| Switch on unavailable | Run Check again after a reboot. Review any block, unknown result or active lock. A running processor needs no activation. |
| Unexpected restart | Save the report and stop testing until the cause is understood. The next activation attempt may warn about the previous boot. |
| A step appears stuck | Refresh and inspect the log. A timeout ends app monitoring, while a detached process may still run. A stale lock clears on restart. |
| No picture | Read the report for a skipped or failed frame test. Check the selected DLL. The vector and tensor tests run independently. |

**Settings → Save to Download** exports all three packed scripts for manual use. Menu runs write reports to Download. They do not import into the app. A menu self-test reads a DLL beside the script, independently of the app’s copy. Use only trusted files and check timestamps before reading a report or PNG.

Uninstalling removes private reports, logs and the imported DLL. Exported files in Download and the module and markers under `/data/local/thor-npu` remain. A restart resets the running kernel. The kit never flashes boot partitions.

[Implementation](../docs/APP.md) · [Build guide](../docs/BUILD.md) · [Project overview](../README.md)
