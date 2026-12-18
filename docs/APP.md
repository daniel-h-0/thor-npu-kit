<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# App Architecture

Implementation reference for the Thor NPU Kit Android app (**0.11.2 development**, `io.github.daniel_h_0.thornpukit`). For installation and usage, see the [Android App Guide](../app/README.md).

![Thor NPU Kit process and privilege boundaries: unprivileged UI process, Thor-only PServerBinder root path, and crash-isolated :probe process.](app-architecture.svg)

## Execution pipeline: from tap to report

1. **Asset staging & verification** ([Work.java](../app/java/thornpu/app/Work.java)) — Copies executable payloads into private `files/run` and checks every file against build-time SHA-256 hashes baked into the APK: the three packed scripts, [status.sh](../app/assets/status.sh), [go.sh](../app/assets/go.sh), [demo.sh](../app/assets/demo.sh), `thor-npu-demo`, `libthorflow_skel.so`, the 10 `.net` files, and (in `-Qairt` builds) `libQnnHtpV73Skel.so`. Native libraries (`libthornpu_probe.so`, `libthornpu_qnn.so`, and QNN's 3 ARM libraries) stay extracted in Android's read-only `lib/arm64-v8a`.
2. **Device gate & root channel** ([Device.java](../app/java/thornpu/app/Device.java), [Root.java](../app/java/thornpu/app/Root.java)) — Requires `Build.MANUFACTURER == "AYN"` and `Build.MODEL` in `{"AYN Thor", "Odin2 Portal"}`. On any other device, `Root` never looks up `PServerBinder`, disables steps/demos/export, and opens directly on **This device**. On supported AYN handhelds, each root call is a single line capped at 200 bytes. The build verifies the [two Android permissions](PRIVACY.md#android-permissions).
3. **Status polling** ([status.sh](../app/assets/status.sh)) — Writes live system state into an app-owned file; the app verifies `uid=0` and the completion marker. "NPU on" requires the remoteproc cDSP state to read `running` (a device-tree node alone is not enough).
4. **Gated activation & detached steps** ([MainActivity.java](../app/java/thornpu/app/MainActivity.java), [go.sh](../app/assets/go.sh)) — **Switch on** unlocks only after a current-boot Check 4 `eligible` or `offline` verdict with SELinux permissive. `go.sh` executes the verified private packed script detached, streaming `<step>.log` until a final `##EXIT <code>` marker. [Report.java](../app/java/thornpu/app/Report.java) parses structured summaries while preserving the raw text.
5. **Offline licences** ([LicencesView.java](../app/java/thornpu/app/LicencesView.java)) — Reads `assets/licenses/` generated from [app/licenses/index](../app/licenses/index) (`NOTICE.txt`, index copy, licence texts, and QAIRT PDF/notice when bundled) completely offline.

## Optional activation after restart

[BootReceiver](../app/java/thornpu/app/BootReceiver.java) handles [BOOT_COMPLETED](https://developer.android.com/reference/android/content/Intent#ACTION_BOOT_COMPLETED) for an opted-in supported device's system user. It schedules a one-shot [JobService](https://developer.android.com/reference/android/app/job/JobService). No privileged service or hook survives a reboot.

[BootJob](../app/java/thornpu/app/BootJob.java) commits the off state before the first check. [BootPolicy](../app/java/thornpu/app/BootPolicy.java) requires a new boot, a recognized user or shell restart, no competing activation and a fresh stock `eligible` Check. The job uses the same verified Work steps in a separate private directory. A successful exit, the matching boot marker, a loaded module and a running cDSP are required to rearm. A device already running or exposing the processor is left alone. The kit never retries a rejected start.

### Using AynRamScript alongside Startup

[AynRamScript 9.2](https://github.com/asa07-salihg/AynRamScript/releases/tag/9.2)
uses AYN’s `/data/boot_start.sh` to start a RAM monitor. The Kit leaves that file
and the monitor alone. Keep a single owner for NPU activation. Both tools can
run on the same boot without chaining scripts, a custom scheduler or an extra delay.

On one rooted 16 GB Thor with firmware 1.0.0.377 and stock NPU boot configuration,
the signed Kit 0.11.1 ran beside the 16 GB Plus profile with Autostart on for
DroidDeck. Times are seconds from kernel boot. The monitor time comes from its
process start ticks and the DSP time from the kernel’s remoteproc event.

| Consecutive normal restarts | RAM monitor started | Vendor writer exited | DSP ready |
| --- | ---: | ---: | ---: |
| First | 5.21 | 65.43 | 93.45 |
| Second | 5.00 | 65.39 | 79.48 |

Each boot produced one successful Check and activation, a matching boot marker,
a running processor with recovery enabled and a rearmed job preference. The Kit
UI stayed closed. A cold DroidDeck launch after the second boot triggered Plus
while the DSP stayed up. These checks cover startup on this unit, not game stability.

**If the Kit misses a boot.** On that Thor, the Kit had previously been marked
stopped despite its enabled preference. Android could resolve the boot receiver
only when stopped packages were included. After adding the Kit to AYN’s App
whitelist and opening the app once, the receiver resolved normally. The original
cause of the stopped flag was not established. Settings checks the recorded boot
against the current one before presenting an earlier success as current.

### Startup timing

On AYN Thor `Thor_V1.0.0.377_20260206_165408_user` the job can begin its read-only Check after 70 seconds. Switch on can start at 75 seconds only when the Kit confirms that Android's own one-shot cDSP writer timed out. That writer could otherwise see the newly created switch and request a second start. Android can schedule the job later. The ten-minute upper limit stays in effect.

[The shared loader check](../scripts/loader.sh) looks for exactly one matching timeout from the current kernel ring and requires both an absent loader switch and a successful process search with no live writer. It retains only a yes/no result. Missing, unreadable or ambiguous evidence leaves the job waiting for 120 seconds. The app can cancel that wait and rechecks the boot, policy and processor state before proceeding. The packed script checks the evidence independently before any early activation. If proof disappears at that point it aborts. Manual activation, the standalone scripts, Odin2 Portal and other firmware retain the two-minute minimum.

**Hardware measurements.** On one Thor running firmware 1.0.0.377, the signed 0.11.0 APK brought the DSP up at 137.3 and 133.6 seconds. The following times are seconds from kernel boot with the signed 0.11.1 update and automatic startup enabled. They exclude time spent shutting down the previous session.

| Test | Vendor writer exited | DSP running |
|---|---:|---:|
| In-place upgrade | 65.7 | 85.3 |
| Concurrent diagnostic query | 65.3 | Skipped |
| First repeat | 65.2 | 107.7 |
| Second repeat | 65.3 | 79.1 |

The diagnostic query contained the literal switch path in its command line. That can match the live-writer check. The early guard stopped before loading the module and disabled automatic activation. After a successful manual Check and Switch on, Startup was enabled again. Both consecutive repeats ran once, with recovery enabled, a matching boot marker and unchanged manual reports. Android controls when the job runs. These timings apply to this device and firmware only.

For future tests, collect timestamps after the job finishes. Avoid commands containing the switch path while the process check runs. Verify one start per boot, the recorded boot ID, the rearmed setting and the running DSP. Use offline fixtures for missing or ambiguous evidence and cancellation. Never force a processor failure.

## Lifecycle and dual-screen layout

- **Crash/resume recovery:** Start records store boot ID and wall-clock time so reopening the app recovers active logs or identifies interrupted runs. UI monitoring timeouts are **2 min** (Check), **6 min** (Switch on), and **15 min** (Self-test); timeouts stop UI watching without killing root processes. Switch on and Self-test each hold a directory lock under `/dev` (`/dev/thor-npu-on`, `/dev/thor-npu-test`) that stops a second run of the same step.
- **Dual-screen presentation:** Expects a single non-default presentation display matching the Thor lower screen's `1080 × 1240` geometry. Any other topology (or turning **Use both screens** off) cleanly collapses to a single-screen tabbed layout. The lower Presentation closes automatically in `onStop()`.

## Live demos

Both **Frame generation** and **Upscaling** run as [DemoPage](../app/java/thornpu/app/DemoPage.java) tabs driven by a short-lived root helper (`thor-npu-demo`, [demo/](../demo/)):

- **Wording & stop reason** ([DemoPage.java](../app/java/thornpu/app/DemoPage.java), [MainActivity.java](../app/java/thornpu/app/MainActivity.java)) — A demo runs only while its tab is shown and switches nothing on for games: the page's title, button, top line and empty stage say so. When the activity stops a running demo (another tab, the app left, a rebuilt layout), the empty stage says what for and that the NPU was left on. With both screens every return to the app builds new pages, so the activity hands that reason to the new page. Nothing is stored: once the app is closed (Back) or its process ends, the page shows only the standing text again.
- **Isolation & cleanup** ([demo.sh](../app/assets/demo.sh), [serve.c](../demo/serve.c)) — Mutually exclusive with Switch on and Self-test. Copies verified assets (plus QNN ARM libraries validated strictly under `/data/app/*/lib/arm64` via `qnn.dir`, and optional `Lossless.dll`) into a private `/data/local/thor-npu-demo.*` folder that is deleted on exit. The helper holds an open FD on the app directory, enforces peer-UID checks on its `demo.sock` `SEQPACKET` socket, pins threads to fast cores with a `uclamp` floor, enforces per-call NPU watchdogs, and auto-exits after 30 s idle or disconnect.
- **Zero-copy IPC** ([proto.h](../demo/proto.h), [DemoLink.java](../app/java/thornpu/app/DemoLink.java), [DemoSession.java](../app/java/thornpu/app/DemoSession.java)) — Fixed 224-byte control messages over `SEQPACKET` paired with a single sealed `memfd` shared memory ring (2 input banks, 2 output banks, and 1 ground-truth buffer).
- **Frame generation** ([FgRenderer.java](../app/java/thornpu/app/FgRenderer.java), [Slots.java](../app/java/thornpu/app/Slots.java)) — Tracks 120 Hz Choreographer vsync slots (tested against jitter, stale timestamps, and missed refreshes via `SlotsTest`). Sends luminance frames to `lsfg-hexagon` on the NPU and blends interpolated frames on the GPU at a 2-game-frame display lag. Late NPU replies repeat the game frame and increment the counter—frames are never synthesized on the GPU.
- **Upscaling** ([UpRenderer.java](../app/java/thornpu/app/UpRenderer.java), [net.c](../demo/net.c)) — Downsamples the 1080p scene by 2×2 to 540p, runs an 8-bit per-channel quantized network on QAIRT 2.52 (never the ROM's 2022 QNN 2.0.1) using zero-copy `rpcmem` and a fixed top performance vote, and recombines neural luminance with bilinear chroma. Each `.net` file holds `q540` (≤600 rows) and `q720` (>600 rows) activation ranges. The two demos never share a helper process because `lsfg-hexagon` holds VTCM for its session lifetime.
- **Cached context loader (`net_graph_load`)** — Built into `net.c` for host apps running QNN in-process: saves/reloads QNN context binaries via `libQnnSystem.so`, keyed by QNN build, network hash, graph layout, dimensions, and encoding. Thor NPU Kit's own helper keeps nothing: it runs as root, and root should not hand QNN bytes from a folder the app can write, so its demo prepares every network at every start.

> [!NOTE]
> **Measured in-app demo performance (lab unit `thor-0001`):**
> - **Frame generation (1080p, 120.00 Hz SurfaceFlinger verified):** 0 missed refreshes and 0 late answers at 2× (**11.25 ms**, 0.8.0 and 0.8.1; **11.15 ms**, 0.8.2), 3× (**19.63 ms**), and 4× (**27.70 ms**, both 0.7.2) NPU time per game frame.
> - **Upscaling (540p → 1080p, 0.4.0 to 0.7.0):** **1.90 ms** (ArtCNN C4F16) and **2.47 ms** (FSRCNNX 16-0-4-1) QNN execute time (10–13% above a root shell's 1.68 and 2.25 ms, with the app drawing and reading back on the GPU at the same time, ~59 pictures a second). Kept (cached) contexts, in a separate ordinary test app, load in **7–9 ms**. Runs and conditions: [lab log](LAB.md#the-live-demos-on-this-thor-2026-12-06-to-07). For multi-unit community Self-test & Check QNN benchmarks, see the **[live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)**.

## This device (unprivileged `:probe` process)

[DeviceView](../app/java/thornpu/app/DeviceView.java) runs entirely without root and works on any arm64 Android 12+ device:

1. **Static facts:** Reads `Build` properties, `/sys/devices/soc0/{machine,soc_id,revision}` (where world-readable), `stat` status of `/dev/fastrpc-cdsp` and `/dev/adsprpc-smd`, and whether `libcdsprpc.so` appears in `/vendor/etc/public.libraries.txt`.
2. **Ask the DSP** ([ProbeService.java](../app/java/thornpu/app/ProbeService.java), [dspinfo.c](../app/native/dspinfo.c)) — Runs in an isolated `:probe` process (10 s timeout, self-terminates after replying) so any vendor library crash or hang cannot affect the main UI. Declares `<uses-native-library android:name="libcdsprpc.so" android:required="false">`, invokes `remote_handle_control(DSPRPC_GET_DSP_INFO)` on domain 3 for attributes 0–11 and 14, and decodes answers via [DspInfo.java](../app/java/thornpu/app/DspInfo.java) (validating Hexagon `ARCH_VER` in `0x60..0x99`, falling back to raw output otherwise; `DOMAIN_SUPPORT=0` is ignored because the Thor's vendor library reports 0 even while answering every other query).
3. **Safety guard:** Because querying a stopped cDSP is untested on AYN's panic-prone kernel family, Ask the DSP is gated to run on supported AYN handhelds (`AYN Thor` and `Odin2 Portal`) **only while the NPU is on**, and disabled on unsupported AYN devices (`Device.isOtherAyn`). Non-AYN devices query freely.
4. **Check QNN** ([qnncheck.c](../app/native/qnncheck.c), [QnnCheck.java](../app/java/thornpu/app/QnnCheck.java), [Nets.java](../app/java/thornpu/app/Nets.java)) — Runs `demo/check.c` + `demo/net.c` inside `:probe` (600 s timeout, **no root**, loading QNN from the app's native library directory and V73 skel via `ADSP_LIBRARY_PATH`). Verifies every layer of all 10 networks against reference arithmetic, checks repeat determinism, and measures 540p execution time. `MainActivity` owns the active probe state (so toggling single/dual-screen layouts never drops an in-flight run or loses results), persists completed reports in `files/run/qnn-check.txt` (with a firmware tag in `qnn-check.meta`, plus `dsp-info.txt` for Ask the DSP), grades every unit symmetrically from its own pass count (all pass / partial / failed), and feeds per-network outcomes into [DemoPage](../app/java/thornpu/app/DemoPage.java) so the Upscaling picker reflects **this device's** measured status. Offered only on supported AYN handhelds with QNN bundled and the NPU running.

## Opt-in anonymous dataset contribution

[Submission.java](../app/java/thornpu/app/Submission.java), [SubmitClient.java](../app/java/thornpu/app/SubmitClient.java), and [ContributeView.java](../app/java/thornpu/app/ContributeView.java) implement explicit, opt-in reporting to the **[live CC0 Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** ([data repository](https://github.com/daniel-h-0/thor-npu-data), [docs/PRIVACY.md](PRIVACY.md)):

- **Strict allow-list serializer (`Submission.java`):** Plain Java (PC-tested via `SubmissionTest` and cross-checked against `schema/report-v1.schema.json` / `tools/validate_report.py`). Emits structured compatibility, HVX, LSFG 1080p, coarse HMX (`channel_mod8_mask` without exact die coordinates), DSP capability, and 10-model QNN metrics while stripping all local file paths, `/data/app/~~...` install tokens, raw logs, and pre-OTA stale benchmark files.
- **HTTPS challenge + PoW + deduplication (`SubmitClient.java`, `intake/`):** Fetches a short-lived signed challenge from `GET /v1/challenge`, solves a lightweight SHA-256 Proof-of-Work puzzle, and posts the report alongside a client-hashed `ANDROID_ID` (`SHA-256`) to `POST /v1/submit` over HTTPS only (`usesCleartextTraffic="false"`). The Cloudflare Worker re-hashes the dedup key with a server pepper in private D1 to block duplicate re-submissions (`409`) while allowing upsert-on-enrichment when a device adds newly completed benchmarks.
- **Automated tests:** Java unit tests (`DeviceTest`, `DspInfoTest`, `QnnCheckTest`, `ReportTest`, `LicencesTest`, `SavedNameTest`, `SlotsTest`, `SubmissionTest`, `SubmitClientTest`) run inside `app/build.ps1`. Python/C/Node suites (`test_validate_report.py`, `test_publish_dataset.py`, `intake/test/worker.test.mjs`, `test_dspinfo_native.py`, `test_qnncheck.py`, `test_demo.py`, `test_app_gate.py`, `test_licences.py`) exercise schema validation, privacy-leak rejection, intake dedup/rate-limiting, native probes, and APK licence completeness.
- **Hardware coverage:** Lab-verified on `thor-0001` (`1.0.0.377`, SELinux permissive) through `0.9.0` (`vc29`, release-signed: in-place upgrade over `0.8.2` keeping `Lossless.dll` and `qnn-check.txt`, dual-screen **Contribute** UI and exact JSON preview validation, live `201 Created` submission and `200 Updated` upsert after persisted **Ask the DSP**, cold-restart persistence, and PR sync; [0.9.0 lab log](LAB.md#090-on-this-thor-2026-12-08); [0.8.2 demos/QNN log](LAB.md#082-on-this-thor-2026-12-08)). Community `0.9.0` reports have also verified volatile `Switch on` (`thor_npu.ko`), Self-test, Ask the DSP, and Check QNN across multiple additional `1.0.0.377` Thors ([live dataset](https://daniel-h-0.github.io/thor-npu-data/)).
- **Not yet tested on hardware:** Other Thor firmware versions, locked-bootloader stock units, interrupted step recovery, single-screen fallback on a 1-display handheld, Share intent output, enforcing SELinux behavior on **This device**, non-Thor / other-AYN devices, active contention beside a running NPU game, and scripts exported to `Download/` run from the settings menu.

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Android App Guide](../app/README.md) · [Build & Test](BUILD.md) · [Lab Log](LAB.md) · [← Back to Thor NPU Kit](../README.md)
