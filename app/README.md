# Thor NPU Kit for Android

Check your **AYN Thor** or **AYN Odin2 Portal** Hexagon NPU, enable it for the current boot without flashing, run accuracy and timing self-tests, try live NPU frame generation and neural upscaling, and optionally share anonymized results to the **[live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)**—all from one app.

![Thor NPU Kit running across both AYN Thor screens: self-test results and 120 Hz timing bars on the upper screen, and the three setup steps on the lower screen.](../docs/images/app-dual-screen.png)

> [!NOTE]
> **Running on another Android device?**
> Thor NPU Kit targets **Snapdragon 8 Gen 2 AYN Thor and AYN Odin2 Portal** *(Thor Lite, Odin2, and Odin2 Mini are excluded)*. On any other arm64 Android 12+ device, the app requests no root access, keeps the steps and live demos disabled, and opens directly on the read-only **[This device](#this-device)** tab. Exported scripts refuse unsupported devices too (`RESULT: not-thor`, nothing written).

---

## Installation

1. Read **[Before you run anything](../README.md#before-you-run-anything)** (especially the SELinux permissive note).
2. Download `thor-npu-0.11.1.apk` from the [releases page](https://github.com/daniel-h-0/thor-npu-kit/releases) and verify its [release signing certificate](../README.md#releases)—or [build your own development APK](../docs/BUILD.md#development-apk).
   - **Upgrading from an older development build?** The app's id is `io.github.daniel_h_0.thornpukit` (since 0.8.0; 0.8.1 is the first release). Older builds (`0.7.2` and earlier) used `thornpu.app`; Android treats them as separate apps, so uninstall `thornpu.app` first *(its private reports and copied DLL will be removed)*.
3. Open the APK on your handheld in **Files** and install it (allowing unknown sources if prompted). Keep the same signing key for future in-place upgrades.
4. Launch **Thor NPU Kit**. On supported AYN handhelds it reads live NPU status through AYN's built-in root service. The Kit requests Android's boot notification for optional startup. Internet access is for reports you submit.

---

## Dual-screen layout

| Upper screen (1080 × 1920) | Lower screen (1080 × 1240) |
|---|---|
| Status bar (NPU state, firmware, uptime, **Refresh**) | **Steps** — Check, Switch on, Self-test |
| **Results** — live step logs, visual scores, saved reports | **Settings** — Use both screens, [Startup](#optional-startup), Save to Download, About, Licences |
| **Frame generation** & **Upscaling** — [live NPU demos](#live-demos) | Confirmations stay on the lower screen; file picker and full reports open on the upper screen |
| **This device** — [rootless chip & DSP inspection](#this-device) | |
| **Contribute** — [opt-in anonymized dataset submission](#contribute-anonymous-results) | |

Toggle **Use both screens** off in Settings (or launch on a single-screen device such as **Odin2 Portal**, or on the Thor's lower panel) to use the single-screen tabbed layout (**NPU**, **Frame generation**, **Upscaling**, **This device**, **Contribute**, **Settings**).

---

## The three steps

### 1. Check *(read-only)*
Tap **Run → Run check**. Inspects your firmware, kernel interface CRCs, chip flags, and NPU state without changing anything. A passing `eligible` or `offline` result from the **current boot** is required before **Switch on** unlocks. If the NPU is already running, skip straight to **Self-test**. *(See [verdict meanings](../docs/VOLUNTEERS.md#read-the-result).)*

### 2. Switch on *(volatile — clears on reboot)*
Save your work and close games first, then read the confirmation prompt carefully.
- Refuses while Android is still starting, then waits for Qualcomm's vendor loader and at least **2 minutes of uptime** before loading the runtime module.
- Enables the compute DSP in RAM without flashing boot partitions. A refused cDSP start can reboot the Thor.
- The module file and boot markers stay in `/data/local/thor-npu`. Android clears the activation at restart.

#### Optional startup

Startup is off by default. The device owner can select **Settings → Startup → Switch on the NPU after restart** after switching it on successfully in the app on a stock boot. Confirm the restart risk. Leave this off if another tool or modified boot image manages your NPU. While a step, a live demo or a **This device** question is at work, the switch can't be turned on; the line under it says what it waits for.

**Using [AynRamScript 9.2](https://github.com/asa07-salihg/AynRamScript/releases/tag/9.2)?** You can enable its **Autostart** for DroidDeck and the Kit’s **Startup** separately. AynRamScript uses AYN’s `/data/boot_start.sh` for RAM management. The Kit schedules its own Android job and leaves that file alone. Keep the Kit as the only tool that starts the NPU. After a restart, check the RAM script’s notification and the Kit’s **Settings → Startup** result independently.

After a normal restart, unlock the device and leave the Kit closed until startup finishes. The Kit runs a fresh Check and can make one activation attempt. It never flashes a partition or installs a startup script. If the Kit is open when the job starts, it skips that boot.

On Thor firmware 1.0.0.377, the Kit can switch on the NPU as early as **75 seconds after boot** if it confirms that Android’s own startup attempt has ended. Otherwise it waits at least two minutes. Other firmware, Odin2 Portal and manual activation keep the two-minute minimum. Android can schedule the job later. [How the Kit checks startup timing](../docs/APP.md#startup-timing).

Check **Settings → Startup** for the result. A failed or interrupted attempt, firmware change, unrecognized restart reason or missed ten-minute startup window turns the option off when the job runs. Android may defer or suppress the job. If needed, run the steps manually. Turning the option off cancels future starts and leaves a running NPU alone.

If Startup stays on but the NPU stays off, check **AYN Settings → App whitelist**. Add Thor NPU Kit if you use **Clear all**. Open the Kit once if Android has already stopped it, then return home. Leave it closed during the next normal restart. A previous successful start only confirms the boot it ran on.

The kit's own **Check QNN** and a game's upscaler run in separate processes. A passing check means the kit could use its own libraries. For DroidDeck, check the live backend line under **In-game upscaler**. `FSR4.1-Lite-GPU (no NPU)` indicates GPU fallback even when the preparation badge says Ready.

### 3. Self-test *(~1 minute)*
- **Run** by itself verifies the HVX vector unit and HMX tensor unit.
- To also benchmark **LSFG frame generation** and verify a generated midpoint frame, tap **Choose** and pick your own `Lossless.dll` from Lossless Scaling. The app copies it into private storage (**Change** / **Remove** manage that copy without touching your original).
- You can leave the app while the test runs. Tap **Report** to inspect the raw output or **Share** to send it via Android's share sheet (nothing uploads automatically).

---

## Reading the results

- **Midpoint flip-book:** Replays two synthetic scene frames alongside the NPU-interpolated midpoint (motion from the NPU, blend on the CPU). Use **Pause**, **Step**, speed (`2`/`4`/`8` fps), **Hide NPU frame**, or tap to zoom.
- **Picture & repeatability:** Reports PSNR (dB) against the ground-truth midpoint alongside the baseline score of repeating the previous frame, plus repeatability across 25 runs.
- **120 Hz NPU timing bars:** Shows mean and worst-case NPU motion time per game frame against the 120 Hz deadline: **16.7 ms** (2× / 60 fps), **25.0 ms** (3× / 40 fps), and **33.3 ms** (4× / 30 fps). Excludes scene rendering and CPU blending.
- **Tensor unit grid:** Tests copy convolutions across 8, 16, 24, and 32 channels, checking whether any wrong values repeat identically across runs. Each `8 × 8` tile represents one output channel (red dots mark wrong values in the workload—not physical die coordinates). The card summarizes whichever widths passed or failed on **your** Thor without assuming a specific fault shape. **A tensor fault does not fail the self-test**, because LSFG frame generation uses the HVX vector unit instead.

![Self-test tensor unit card showing exact 8 and 16 channel layers and six repeatable red fault locations in channels 16 to 31.](../docs/images/tensor-fault-grid.png)

---

## Live demos

Both demos require the NPU to be **on** (current boot) with no step running. Leaving the tab or app automatically stops the demo and cleans up its short-lived root helper.

The two tabs are demos inside the Kit. Starting one switches nothing on in your games, and stopping one leaves the NPU on. A game gets NPU frame generation or upscaling from the app that runs it, if that app supports the NPU. To have the NPU switched on after a restart, see [Optional startup](#optional-startup).

### Frame generation

Draws a moving 1080p scene at the screen's rate ÷ multiplier, sends each pair of game frames to the NPU for LSFG optical flow (using the `Lossless.dll` selected under Self-test), and blends intermediate frames on the GPU. *(First launch with a new DLL takes up to a minute to prepare the engine.)*

![Live Frame generation demo running at 3x on a 120 Hz display with zero missed refreshes and 19.63 ms NPU time per 25.0 ms game frame.](../docs/images/demo-framegen.png)

- **Show:** `Generated` (NPU frame gen on), `Game rate` (held base frames), or `Every refresh` (every refresh drawn by the scene, the reference)
- **Multiplier:** `2×` (60 fps), `3×` (40 fps), or `4×` (30 fps)
- **Mark generated frames:** Draws a subtle corner indicator on every interpolated frame
- **NPU readout:** Once per second, shows refresh rate, frames generated, NPU time vs. frame budget, and answer latency vs. deadline. If the NPU misses a deadline, the previous game frame repeats and is counted—frames are never faked on the GPU.

### Upscaling

Renders the scene at `960 × 540` and doubles it to `1920 × 1080` on the NPU via **Qualcomm QNN (QAIRT 2.52)** when built with `-Qairt` (the ROM's 2022 QNN 2.0.1 cannot run these 8-bit per-channel weights and is never used here). Neural output supplies luminance; bilinear provides chroma.

![Live Neural upscaling demo showing split-screen neural versus bilinear comparison, network selection pills, wide-layer warning, and zoom controls.](../docs/images/demo-upscaling.png)

| Category | Networks | Layout & empirical note |
|---|---|---|
| **16-channel** | `FSRCNNX 16-0-4-1`, `ArtCNN C4F16`, `SESR M5 / M7 / M11` | Standard ≤16-ch layers (~1.7–4.7 ms/frame); exact on units with intact or wide-layer-only HMX faults, fails on chips with faults inside ≤16-ch lanes |
| **32–64 channel** | `QuickSRNet S`, `QuickSRNet M`, `QuickSRNet L` | Standard 32-ch / 64-ch layers (~1.0–11.6 ms/frame); exact on intact-HMX Thors, hits faults on chips with wide-layer defects |
| **Slot-masked 36-ch (`-guard`)** | `QuickSRNet S, guarded`, `QuickSRNet M, guarded` | Experimental layouts leaving channel slots `7, 15, 23, 31` idle (~2.7–5.2 ms/frame)—helps chips whose faults fall on specific wide lanes, unnecessary on intact chips, and cannot bypass every defect pattern |

Before **Check QNN** has run, the picker shows neutral layout facts for each model. Once you run **Check QNN** under **This device**, its results stay saved and the picker immediately highlights which models are verified exact (green) or computed wrong outputs / varied between repeats (amber) on **your** Thor.

- **Controls:** **Show** (`Split` with network left / bilinear right, `Network`, `Bilinear`, or native `1080p`), **Pixels** (`1:1` or `2:1`, drag to pan), and **Pause the scene**.
- **Readout:** Reports pure QNN execute time, total helper time including copies, and live PSNR (dB) vs. native 1080p every second. *(See [App Architecture](../docs/APP.md#live-demos) for benchmark details.)*

---

## This device

Read-only chip and compute DSP inspection requiring **zero root access**—works on any arm64 Android 12+ device.

- **Device facts:** Manufacturer, model, SoC (`Build.SOC_MODEL`), board, Android version, `/sys/devices/soc0` fields (where readable), FastRPC device node visibility, and whether `libcdsprpc.so` is exposed to apps.
- **Ask the DSP:** Queries FastRPC capabilities (Hexagon architecture, unsigned PD support, HVX contexts, VTCM size, HMX) inside a crash-isolated `:probe` process (10 s timeout) and persists the readout across restarts. Because querying a disabled cDSP is untested on AYN's kernel family, this button activates on supported AYN handhelds (AYN Thor, Odin2 Portal) **only while the NPU is on**, stays disabled on unsupported AYN devices, and runs freely on non-AYN devices.
- **Check QNN *(AYN Thor & Odin2 Portal, NPU on, no root)*:** Runs all 10 Upscaling networks directly inside the app's `:probe` process (up to 10 minutes), verifying every layer against reference arithmetic, checking repeat determinism, and measuring 540p execution speed. Completed results stay saved for this device and automatically update the **Upscaling** picker.
- **Share:** Exports the facts, decoded DSP answers, raw probe lines, and QNN check results through Android's chooser (available on both the **Compute DSP** and **QNN in this app** cards).

---

## Contribute anonymous results

Open the **Contribute** tab (or tap **Contribute** on **This device** / the link under **Steps** once Check finishes) to optionally share your anonymized summary to the **[live Community Dataset Dashboard](https://daniel-h-0.github.io/thor-npu-data/)** ([CC0-1.0 data repository](https://github.com/daniel-h-0/thor-npu-data)):

- **Submit anytime after Check (or enrich later):** Submit right after Step 1 (**Check**), or run **Self-test**, **Ask the DSP**, and **Check QNN** first to include HVX, LSFG 1080p, HMX, DSP, and 10-model QNN metrics. Running more benchmarks later lets you **Update submission** in place rather than duplicating your unit. Other arm64 devices can also contribute rootless chip & DSP facts (public views spotlight **AYN Thor** and **Odin2 Portal** separately).
- **Full transparency before sending:** The screen lists what is and isn't included, displays the complete exact JSON preview, and requires an unchecked-by-default consent box acknowledging publication under **CC0 1.0 (Public Domain)** and irreversibility (the checkbox automatically resets whenever new benchmarks change the payload).
- **Duplicate prevention:** Sends a separate one-way SHA-256 hash derived from Android's app-scoped `ANDROID_ID` (never published, stored privately as an HMAC on the intake server) to block duplicate re-submissions of unchanged results while letting new benchmarks enrich your entry.
- **Offline option:** Use **Copy JSON** or **Share JSON** to inspect or export the anonymized payload without touching the network.

Read the full details in **[Privacy, Anonymization & Public Dataset Policy](../docs/PRIVACY.md)** or browse live submissions at **[daniel-h-0.github.io/thor-npu-data](https://daniel-h-0.github.io/thor-npu-data/)**.

---

## Settings, troubleshooting & removal

| Symptom | What to do |
|---|---|
| **No root access** | The app can't reach AYN's root service. Turn **Force SELinux** off in Thor settings, then tap **Refresh**. *(While off, any installed app can use that root service—[install only apps you trust](../README.md#before-you-run-anything).)* |
| **Switch on unavailable** | Read the inline note: run **Check** once after every reboot, make sure **Force SELinux** is off, or verify the NPU isn't already running. |
| **A demo stops when you leave its tab or the app** | Expected. **Frame generation** and **Upscaling** are [live demos](#live-demos) that run only while their tab is open. Only the demo stops: the status bar still shows **NPU on**. To have the NPU switched on after a restart, use [**Settings → Startup**](#optional-startup). |
| **Startup switch is greyed out** | Read the line under it. It needs a successful **Check** and **Switch on** in the app since the last restart, and it waits while a step, a live demo or a **This device** question is at work. |
| **Unexpected restart** | Save any available report and pause testing; the next Switch on attempt may warn about the previous boot (once, after a restart nobody asked for). |
| **Step appears stuck** | Tap **Refresh** and inspect the log. Monitoring timeouts stop UI tracking without killing detached root jobs; stale `/dev` locks clear on reboot. |
| **No picture in Self-test** | Inspect the report for a skipped/failed frame test and verify your selected `Lossless.dll`. Vector and tensor tests still run independently. |

- **Settings → Licences:** Browse every component's licence, copyright, source, and modification notes completely offline (including Qualcomm's QAIRT PDF rendered page by page).
- **Settings → Save to Download:** Exports all three packed scripts under their exact `Download/*.sh` names for manual execution via **Thor settings → Run script as Root** (cleans up prior app-owned copies; recognizes an identical existing copy as already up to date, and notifies you if a different unowned file occupies a filename). Menu runs write reports to `Download/` and read `Lossless.dll` beside the script—separate from the app's private copies.
- **Uninstalling:** Deletes the app's private reports, logs, and copied `Lossless.dll`. Exported files in `Download/` and the module and markers under `/data/local/thor-npu` remain. A self-test or demo stopped hard can leave its private copy (`/data/local/thor-npu-test.*`, `/data/local/thor-npu-demo.*`), removed at the next one's start. A restart resets the running kernel—boot partitions are never touched.

[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/) · [App Architecture](../docs/APP.md) · [Build Guide](../docs/BUILD.md) · [← Back to Thor NPU Kit](../README.md)
