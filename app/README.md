# Thor NPU Kit for Android

Use the app to check compatibility, start the processor for this boot and inspect saved test results. The app runs the same packed scripts as Thor settings.

**Release 0.8.1.** It runs the three steps, Check, Switch on and Self-test, which ran from the factory NPU state on the tested Thor (0.3.2, 2026-12-06). It has two live demos on the NPU, frame generation and neural upscaling (since 0.4.0), and **This device**: what any app may read about the chip and its compute DSP, without root, with **Check QNN** on the Thor (0.5.0 and 0.6.0). 0.7.0 added eight networks from Qualcomm's AIMET model zoo to Upscaling and **Settings → Licences** (run on the Thor on 2026-12-08). 0.7.2 wraps the demos' choice rows, so every network can be chosen, fixes frame generation's refresh count, which 0.7.0 ran ahead, and saves the scripts to Download only under their own names (run on the Thor on 2026-12-08, as built at 0fc5b50 with the old id; 0.7.1, its first cut, never left the PC). 0.8.0 took the id `io.github.daniel_h_0.thornpukit` and the release key (run on the Thor on 2026-12-08, as built at 718f5af). 0.8.1, the first release, is 0.8.0's app under its own version. Measurements and their dates are in the [app design](../docs/APP.md) and the [lab log](../docs/LAB.md). For a compatibility report alone, use the [standalone check](../docs/VOLUNTEERS.md).

**Off an AYN Thor** (any device whose maker and model are not AYN's `AYN` and `AYN Thor`) the app asks for no root access, its steps and demos stay off and the header says why; This device still works. The exported scripts refuse there too, before they write anything: Check answers `RESULT: not-thor` in one line, with no report.

## Installation

1. Review the [device requirements and risks](../README.md#before-you-run-anything). This kit targets Snapdragon 8 Gen 2 Thors. The Thor Lite is excluded.
2. Download the APK from the [releases page](https://github.com/daniel-h-0/thor-npu-kit/releases) and check that it carries the [release key's certificate](../README.md#releases), or [build the development APK](../docs/BUILD.md#development-apk) and verify its SHA-256 (a development build carries your own local key). Install only a trusted build. The app's id is `io.github.daniel_h_0.thornpukit`. Builds up to 0.7.2 had the id `thornpu.app`: Android treats them as another app, so uninstall that one first (its private copies and results go with it).
3. Transfer the APK (`thor-npu-0.8.1.apk`, or your build's `app/out/thor-npu-<version>.apk`) to the Thor. Open it in Files and follow Android’s installation prompts. Android may ask you to allow installation from that source. For updates use the same signing key. Uninstalling to change keys clears the app’s private copies and results.
4. Open **Thor NPU Kit** on the upper screen. On launch and on return, it uses AYN’s root service to read status. The app requests no Android permissions. Its privileged scripts can still read device state and change the running system.

## Controls

| Upper screen | Lower screen |
|---|---|
| Current processor state, firmware, time since restart and **Refresh** | **Steps** with Check, Switch on and Self-test |
| **Results**: live log during a step, then results or a selected report | **Settings** with Use both screens, Save to Download, About and Licences |
| **Frame generation** and **Upscaling**: the [live demos](#live-demos) | |
| **This device**: the chip and its compute DSP, [read without root](#this-device) | |

Turn **Use both screens** off for one row of tabs on one screen: **NPU** (the steps with the results), **Frame generation**, **Upscaling**, **This device** and **Settings**. Opening on the lower panel, or an ambiguous display arrangement, also uses one screen. In dual-screen mode confirmations stay on the lower panel. The file picker and reports open on the upper panel.

### 1. Check

Tap **Run → Run check**. A fresh passing result from this boot is required to activate. Review the [result meanings](../docs/VOLUNTEERS.md#read-the-result). If the processor is already running, skip to Self-test. A previous-boot result is retained for reference.

### 2. Switch on

Save your work and close games first. Read the confirmation before proceeding. Activation may wait for Android’s loader and at least two minutes of uptime. It rechecks compatibility, records the attempt, adjusts crash handling, loads a module if needed and starts the processor. A refused start can reboot the Thor.

Use **Refresh** to check the current state. The kit does not start at boot. A restart clears runtime activation, although other boot modifications can independently start the processor.

### 3. Self-test

**Run** alone checks the vector and tensor workloads. For the generated picture and motion timings, tap **Choose** and select your own `Lossless.dll` from Lossless Scaling. The app copies it into private storage. **Change** replaces that copy and **Remove** deletes it. The original stays where you selected it.

Allow about a minute. You can leave and return while the step runs. **Report** opens the text, and **Share** opens Android’s chooser. Review it before sharing. No report is uploaded automatically.

## Read the results

- **The animation** under the self-test's result plays two synthetic scene frames and the midpoint between them: the NPU computed the motion and the CPU drew the picture. **Pause**, **Step**, the speed (2, 4 or 8 a second) and **Hide NPU frame** help to compare; tap the picture to zoom. The scoring uses the known midpoint. The animation replays saved images.
- **Picture** uses PSNR in dB. Higher means closer to the known midpoint. The test compares that score with repeating the previous frame. Repeatability counts matching motion checksums.
- **NPU time per game frame** is the NPU's motion work for one game frame, against the time a game frame has at 120 Hz output: 16.7 ms at 2× (60 fps), 25 ms at 3× (40 fps) and 33.3 ms at 4× (30 fps). Each row gives the mean and the longest; the bar shows both against that budget. The timer excludes scene generation, input preparation, blending and presentation.
- **Tensor unit** reports each tested channel width. The grid shows the widest run with wrong values: one 8 × 8 block per output channel, counted from zero, red where values were wrong. It describes the workload, not a place on the chip. A tensor fault does not fail the self-test: frame generation doesn't use that unit.

## Live demos

Both demos need the NPU on (Switch on, this boot) and no step at work. **Start** begins one, **Stop** ends it. A demo runs only while its tab is shown: leaving the tab or the app stops it. The steps wait while a demo runs. Each demo has a root helper of its own, started through the same root service. It serves this app alone and ends with the demo.

### Frame generation

A moving scene is drawn as a game at the screen's rate divided by the multiplier. The NPU computes the motion between each pair of game frames (LSFG's flow, from your `Lossless.dll`: choose it under Self-test first). The GPU then draws the frames between. The first start after a new DLL prepares the engine, which can take up to a minute.

- **Show**: **Generated** (frame generation on), **Game rate** (each game frame held, for comparison) or **Every refresh** (the scene drawn at the full rate, the ideal to compare with).
- **Multiplier**: 2×, 3× or 4×, from 60, 40 or 30 game frames a second at 120 Hz.
- **Mark generated frames** puts a small square in the top right corner of every generated frame.

The readout, once a second, gives the screen's rate, the frames shown and generated, the NPU's time per game frame against the time a game frame has, and the work around it. It also shows how long the NPU's answer took against when it was due. A generated frame whose motion is late is never made another way: the game frame shows again and is counted.

### Upscaling

The scene is drawn at 960 × 540, as a game drawn smaller with its own antialiasing. A network on the NPU doubles it to 1920 × 1080 through Qualcomm's QNN runtime (QAIRT 2.52), which the app carries when it is built with `-Qairt`. A build without it says so on this tab. **Network** picks one of ten: FSRCNNX 16-0-4-1 or ArtCNN C4F16; SESR M5, M7 or M11; QuickSRNet S, M or L; or QuickSRNet S or M, guarded. QuickSRNet's layers are 32 or 64 channels wide. The Thor tested gets some outputs of layers wider than 16 channels wrong now and then, which shows as flicker; the picker says so under such a network, and Check QNN measures it on your unit. The guarded layouts leave the channel slots that unit gets wrong idle, and give the same answer. **Show** offers a split view (network left, bilinear right), each alone, or the scene drawn at 1080p. **Pixels** is 1:1 or 2:1, and you drag to pan. **Pause the scene** freezes it. The network makes the brightness; the colour comes from the bilinear picture. The readout gives the NPU time per picture (QNN's execute alone), the helper's whole time with its copies, and, every second, both pictures' PSNR against the scene drawn at 1080p.

The networks run only with their own numbers: 8-bit weights with a scale for each output channel. That is the runtime, the numbers and the performance vote of the NPU upscaler used for the DroidDeck work. The Thor's own 2022 Qualcomm library cannot run them that way, so the app never uses it here. The measurements are in the [app design](../docs/APP.md#live-demos).

## This device

What any app may read about this device's chip and compute DSP, without root and without changing anything. It works on any arm64 device with Android 12 or later, the Thor included. Off the Thor the app opens on this tab.

- **This device** lists the maker and model, the chip (`Build.SOC_MODEL`), board and Android version. It also lists the chip's own id from `/sys/devices/soc0` where apps may read it, which FastRPC device nodes this app can see, and whether the vendor offers `libcdsprpc.so` to apps.
- **Ask the DSP** puts FastRPC's capability query to the compute DSP through the vendor's library. The answer covers its Hexagon architecture, whether apps may run code on it, its vector units (HVX), its fast memory (VTCM) and its matrix unit (HMX) as the firmware reports it. It reads only and sends no code to the DSP. It runs in a process of its own, which ends after each answer or after 10 seconds without one, so a vendor library that fails can't take the app down. Whether the query is safe while the compute DSP is switched off is not known, and the tab says so. So on the Thor it asks only while the NPU is on, and never while a step or demo is at work. On other AYN devices, which share the Thor's kernel family and may have the DSP switched off, it doesn't ask at all.
- **The probe's own lines** follow the answers in words: every index's rc and value as the DSP gave them.
- **QNN in this app** says whether this build carries the QNN runtime for that DSP's generation. This build carries V73, the Thor's. On the Thor, **Check QNN** runs the upscaling demo's own check inside the app, without root: each network prepared on the NPU, every layer checked against the reference, and QNN's time for a 960 × 540 picture. It puts code on the DSP, so it runs only on the Thor, with the NPU on and nothing else at work, and steps and demos wait while it runs. It takes up to ten minutes.
- **Share** sends the facts, the answers, the probe's own lines and the QNN check's, if it ran, through Android's chooser. Nothing is sent automatically.

The answers are read in the order of Qualcomm's open-source FastRPC header. If the architecture answer does not look like a Hexagon version, the answers are shown raw. **Domain support** is the library's own answer: the Thor's says 0 although its DSP answers everything else. An ordinary test app on the Thor asked indexes 0 to 10 and got every answer (2026-12-03, SELinux enforcing as well as permissive). This tab answered on the Thor on 2026-12-07 (SELinux permissive): Hexagon V73, 4 vector contexts, 8 MiB of VTCM, indexes 11 and 14 refused. Other devices are untried.

## Troubleshooting and removal

| Symptom | What to do |
|---|---|
| No root access | The app can't reach AYN's root service. If **Force SELinux** is on in Thor settings, the kit needs it off; then tap Refresh. While it is off, any installed app can use that service, so [install only apps you trust](../README.md#before-you-run-anything). Other errors are shown as they are. |
| Switch on unavailable | The note under it says why: run Check first (once after every restart), turn Force SELinux off, or the NPU is on already. A Check that refuses says why in its answer. |
| Unexpected restart | Save the report and stop testing until the cause is understood. The next activation attempt may warn about the previous boot. |
| A step appears stuck | Refresh and inspect the log. A timeout ends app monitoring, while a detached process may still run. A stale lock clears on restart. |
| No picture | Read the report for a skipped or failed frame test. Check the selected DLL. The vector and tensor tests run independently. |

**Settings → Licences** lists every part of the app with its licence, copyright holder, source and changes, and opens each licence text and the NOTICE from the app itself, offline (Qualcomm's licence, a PDF, a page at a time).

**Settings → Save to Download** exports all three packed scripts for manual use. It first removes the app's own earlier copies, under any name, and saves each script only under its own name, because the menu finds a script only as `Download/*.sh`: if another file in Download already has that name, that script is not saved and the note says which file to delete. Menu runs write reports to Download. They do not import into the app. A menu self-test reads a DLL beside the script, independently of the app’s copy. Use only trusted files and check timestamps before reading a report or PNG.

Uninstalling removes private reports, logs and the imported DLL. Exported files in Download and the module and markers under `/data/local/thor-npu` remain. A self-test or demo stopped hard can leave its private copy (`/data/local/thor-npu-test.*`, `/data/local/thor-npu-demo.*`), removed at the next one's start. A restart resets the running kernel. The kit never flashes boot partitions.

[Implementation](../docs/APP.md) · [Build guide](../docs/BUILD.md) · [Project overview](../README.md)
