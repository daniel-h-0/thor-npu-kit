<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# App Architecture

Implementation reference for the Thor NPU Kit Android app (**0.8.1**, `io.github.daniel_h_0.thornpukit`). For installation and usage, see the [Android App Guide](../app/README.md).

![Thor NPU Kit process and privilege boundaries: unprivileged UI process, Thor-only PServerBinder root path, and crash-isolated :probe process.](app-architecture.svg)

## Execution pipeline: from tap to report

1. **Asset staging & verification** ([Work.java](../app/java/thornpu/app/Work.java)) — Copies executable payloads into private `files/run` and checks every file against build-time SHA-256 hashes baked into the APK: the three packed scripts, [status.sh](../app/assets/status.sh), [go.sh](../app/assets/go.sh), [demo.sh](../app/assets/demo.sh), `thor-npu-demo`, `libthorflow_skel.so`, the 10 `.net` files, and (in `-Qairt` builds) `libQnnHtpV73Skel.so`. Native libraries (`libthornpu_probe.so`, `libthornpu_qnn.so`, and QNN's 3 ARM libraries) stay extracted in Android's read-only `lib/arm64-v8a`.
2. **Device gate & root channel** ([Device.java](../app/java/thornpu/app/Device.java), [Root.java](../app/java/thornpu/app/Root.java)) — Requires `Build.MANUFACTURER == "AYN"` and `Build.MODEL == "AYN Thor"`. Off a Thor, `Root` never looks up `PServerBinder`, disables steps/demos/export, and opens directly on **This device**. On a Thor, each root call is a single line capped at 200 bytes; the manifest requests zero Android permissions.
3. **Status polling** ([status.sh](../app/assets/status.sh)) — Writes live system state into an app-owned file; the app verifies `uid=0` and the completion marker. "NPU on" requires the remoteproc cDSP state to read `running` (a device-tree node alone is not enough).
4. **Gated activation & detached steps** ([MainActivity.java](../app/java/thornpu/app/MainActivity.java), [go.sh](../app/assets/go.sh)) — **Switch on** unlocks only after a current-boot Check 4 `eligible` or `offline` verdict with SELinux permissive. `go.sh` executes the verified private packed script detached, streaming `<step>.log` until a final `##EXIT <code>` marker. [Report.java](../app/java/thornpu/app/Report.java) parses structured summaries while preserving the raw text.
5. **Offline licences** ([LicencesView.java](../app/java/thornpu/app/LicencesView.java)) — Reads `assets/licenses/` generated from [app/licenses/index](../app/licenses/index) (`NOTICE.txt`, index copy, licence texts, and QAIRT PDF/notice when bundled) completely offline.

## Lifecycle and dual-screen layout

- **Crash/resume recovery:** Start records store boot ID and wall-clock time so reopening the app recovers active logs or identifies interrupted runs. UI monitoring timeouts are **2 min** (Check), **6 min** (Switch on), and **15 min** (Self-test); timeouts stop UI watching without killing root processes. Switch on and Self-test each hold a directory lock under `/dev` (`/dev/thor-npu-on`, `/dev/thor-npu-test`) that stops a second run of the same step.
- **Dual-screen presentation:** Expects a single non-default presentation display matching the Thor lower screen's `1080 × 1240` geometry. Any other topology (or turning **Use both screens** off) cleanly collapses to a single-screen tabbed layout. The lower Presentation closes automatically in `onStop()`.

## Live demos

Both **Frame generation** and **Upscaling** run as [DemoPage](../app/java/thornpu/app/DemoPage.java) tabs driven by a short-lived root helper (`thor-npu-demo`, [demo/](../demo/)):

- **Isolation & cleanup** ([demo.sh](../app/assets/demo.sh), [serve.c](../demo/serve.c)) — Mutually exclusive with Switch on and Self-test. Copies verified assets (plus QNN ARM libraries validated strictly under `/data/app/*/lib/arm64` via `qnn.dir`, and optional `Lossless.dll`) into a private `/data/local/thor-npu-demo.*` folder that is deleted on exit. The helper holds an open FD on the app directory, enforces peer-UID checks on its `demo.sock` `SEQPACKET` socket, pins threads to fast cores with a `uclamp` floor, enforces per-call NPU watchdogs, and auto-exits after 30 s idle or disconnect.
- **Zero-copy IPC** ([proto.h](../demo/proto.h), [DemoLink.java](../app/java/thornpu/app/DemoLink.java), [DemoSession.java](../app/java/thornpu/app/DemoSession.java)) — Fixed 224-byte control messages over `SEQPACKET` paired with a single sealed `memfd` shared memory ring (2 input banks, 2 output banks, and 1 ground-truth buffer).
- **Frame generation** ([FgRenderer.java](../app/java/thornpu/app/FgRenderer.java), [Slots.java](../app/java/thornpu/app/Slots.java)) — Tracks 120 Hz Choreographer vsync slots (tested against jitter, stale timestamps, and missed refreshes via `SlotsTest`). Sends luminance frames to `lsfg-hexagon` on the NPU and blends interpolated frames on the GPU at a 2-game-frame display lag. Late NPU replies repeat the game frame and increment the counter—frames are never synthesized on the GPU.
- **Upscaling** ([UpRenderer.java](../app/java/thornpu/app/UpRenderer.java), [net.c](../demo/net.c)) — Downsamples the 1080p scene by 2×2 to 540p, runs an 8-bit per-channel quantized network on QAIRT 2.52 (never the ROM's 2022 QNN 2.0.1) using zero-copy `rpcmem` and a fixed top performance vote, and recombines neural luminance with bilinear chroma. Each `.net` file holds `q540` (≤600 rows) and `q720` (>600 rows) activation ranges. The two demos never share a helper process because `lsfg-hexagon` holds VTCM for its session lifetime.
- **Cached context loader (`net_graph_load`)** — Built into `net.c` for host apps running QNN in-process: saves/reloads QNN context binaries via `libQnnSystem.so`, keyed by QNN build, network hash, graph layout, dimensions, and encoding. Thor NPU Kit's own helper keeps nothing: it runs as root, and root should not hand QNN bytes from a folder the app can write, so its demo prepares every network at every start.

> [!NOTE]
> **Measured in-app performance (1 Thor):**
> - **Frame generation (1080p, 120.00 Hz SurfaceFlinger verified):** 0 missed refreshes and 0 late answers at 2× (**11.25 ms**, 0.8.0 and 0.8.1), 3× (**19.63 ms**), and 4× (**27.70 ms**, both 0.7.2) NPU time per game frame.
> - **Upscaling (540p → 1080p, 0.4.0 to 0.7.0):** **1.90 ms** (ArtCNN C4F16) and **2.47 ms** (FSRCNNX 16-0-4-1) QNN execute time (10–13% above a root shell's 1.68 and 2.25 ms, with the app drawing and reading back on the GPU at the same time, ~59 pictures a second). Kept (cached) contexts, in a separate ordinary test app, load in **7–9 ms**. Runs and conditions: [lab log](LAB.md#the-live-demos-on-this-thor-2026-12-06-to-07).

## This device (unprivileged `:probe` process)

[DeviceView](../app/java/thornpu/app/DeviceView.java) runs entirely without root and works on any arm64 Android 12+ device:

1. **Static facts:** Reads `Build` properties, `/sys/devices/soc0/{machine,soc_id,revision}` (where world-readable), `stat` status of `/dev/fastrpc-cdsp` and `/dev/adsprpc-smd`, and whether `libcdsprpc.so` appears in `/vendor/etc/public.libraries.txt`.
2. **Ask the DSP** ([ProbeService.java](../app/java/thornpu/app/ProbeService.java), [dspinfo.c](../app/native/dspinfo.c)) — Runs in an isolated `:probe` process (10 s timeout, self-terminates after replying) so any vendor library crash or hang cannot affect the main UI. Declares `<uses-native-library android:name="libcdsprpc.so" android:required="false">`, invokes `remote_handle_control(DSPRPC_GET_DSP_INFO)` on domain 3 for attributes 0–11 and 14, and decodes answers via [DspInfo.java](../app/java/thornpu/app/DspInfo.java) (validating Hexagon `ARCH_VER` in `0x60..0x99`, falling back to raw output otherwise; `DOMAIN_SUPPORT=0` is ignored because the Thor's vendor library reports 0 even while answering every other query).
3. **Safety guard:** Because querying a stopped cDSP is untested on AYN's panic-prone kernel family, Ask the DSP is gated to run on an AYN Thor **only while the NPU is on**, and disabled on other AYN devices (`Device.isOtherAyn`). Non-AYN devices query freely.
4. **Check QNN** ([qnncheck.c](../app/native/qnncheck.c), [QnnCheck.java](../app/java/thornpu/app/QnnCheck.java)) — Runs `demo/check.c` + `demo/net.c` inside `:probe` (600 s timeout, **no root**, loading QNN from the app's native library directory and V73 skel via `ADSP_LIBRARY_PATH`). Verifies every layer of all 10 networks against reference arithmetic and measures 540p execution time. Offered only on a Thor with QNN bundled and the NPU running.

## Automated coverage & untested edges

- **Automated tests:** Java unit tests (`DeviceTest`, `DspInfoTest`, `QnnCheckTest`, `ReportTest`, `LicencesTest`, `SavedNameTest`, `SlotsTest`) run inside `app/build.ps1`. Python/C suites ([test_dspinfo_native.py](../tests/test_dspinfo_native.py), [test_qnncheck.py](../tests/test_qnncheck.py), [test_demo.py](../tests/test_demo.py), [test_app_gate.py](../tests/test_app_gate.py), [test_licences.py](../tests/test_licences.py)) exercise native probes, fake QNN backends under ASan/UBSan, identity gates, and APK licence completeness.
- **Hardware coverage:** Verified on one AYN Thor (firmware `1.0.0.377`, SELinux permissive) through `0.8.1` (`vc25`, release-signed, Check QNN 7/10 exact, FG 2× 120.00 Hz / 0 missed; [lab log](LAB.md#the-first-release-on-this-thor-2026-12-08)).
- **Not yet tested on hardware:** Interrupted step recovery, single-screen fallback on a 1-display handheld, Share intent output, enforcing SELinux behavior on This device, non-Thor / other-AYN devices, active contention beside a running NPU game, the post-0.6.1 Switch on and Self-test scripts at all (only their Check has run), and any script exported to `Download/` run from the settings menu.

[Android App Guide](../app/README.md) · [Build & Test](BUILD.md) · [Lab Log](LAB.md) · [← Back to Thor NPU Kit](../README.md)
