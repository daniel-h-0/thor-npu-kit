<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# How It Works: Technical Findings

This page explains why the AYN Thor's Hexagon NPU is unavailable at boot, how Thor NPU Kit enables it safely in RAM without flashing boot partitions, and what hardware behavior has been proven so far.

## Why the NPU is disabled at boot

The Snapdragon 8 Gen 2 (QCS8550, SKU `QCS_KALAMAP-3-AC`) on the tested Thor reports its neural processing block as a **subset part** (`nsp=0x1`, `subset_parts=8000`). Although the base device tree enables the compute DSP and the system ships Qualcomm's driver, signed firmware (`cdsp.mdt`), and reserved memory, the boot chain rewrites `/soc/remoteproc-cdsp@32300000` to `status = "no"`. Linux therefore skips creating the cDSP device on boot.

The flag and the observed boot behavior explain why the kit targets this node. Other devices may have different flags or faults.

Rather than flashing a modified `vendor_boot` or `dtbo` image, Thor NPU Kit takes a **volatile runtime approach**:

![Stock boot disables remoteproc-cdsp while Thor NPU Kit flips the in-memory status to ok without touching boot partitions.](runtime-activation.svg)

## Runtime activation and safety guards

Every step enforces strict boundaries before touching kernel state:

1. **Hard device identity gate** ([identity.sh](../scripts/identity.sh)) — All three scripts check `ro.product.manufacturer=AYN` and `ro.product.model=AYN Thor` before writing anything. Any mismatch (or unreadable property) aborts immediately; Check outputs a single `not-thor` line with no file written. *(Chip IDs like `QCS_KALAMAP` / `soc_id 603` are written into the local report, not required, since they are confirmed on only one unit so far.)*
2. **Shared preflight** ([preflight.sh](../scripts/preflight.sh)) — Independently validates device-tree status, remoteproc state, SELinux mode, and kernel symbol CRCs against vendor modules. If the cDSP is already registered (`offline`), module checks are skipped. Unreadable prerequisites always fail closed.
3. **Boot-race protection** ([thor-npu-on.in.sh](../scripts/thor-npu-on.in.sh)) — Refuses to run before `sys.boot_completed=1`, waits for Qualcomm's vendor cDSP loader helper to finish (observed ~61 s on a stock boot), and enforces a **120-second uptime floor**. Creating the device too early could let the vendor loader race ahead of recovery setup.
4. **Crash-guard marker** — Records the boot ID under `/data/local/thor-npu` and disables crash-dump mode (verifying both) before loading the module, so a failed start reboots instead of hanging on a dump screen and flags a warning on the next run.
5. **Minimal in-memory patch** ([thor_npu.c](../module/thor_npu.c)) — Verifies the exact node path, `compatible` string, and `status = "no"`, redirects the in-memory status pointer to `"ok"`, and asks Linux to instantiate the platform device. If device creation fails, the pointer is restored cleanly. On success, the module stays resident to keep the pointer valid until reboot, and the script enables remoteproc recovery before starting the DSP.

> [!WARNING]
> **Known kernel limits:**
> - `thor_npu.ko` targets the Android 13 Linux 5.15 ABI; its `__cfi_check` symbol is a compatibility stub and does not validate indirect calls.
> - A refused cDSP firmware start can panic and reboot this kernel. Three unexplained reboots occurred during earlier NPU testing; their root cause remains unknown.
> - Loader success and the [ELF tests](../tests/test_module.py) check compatibility only. The startup guards reduce known risks.
> - Crash-dump mode remains modified until reboot, and the activation clears on restart (the module file and the boot markers stay in `/data/local/thor-npu`).

## How scripts run safely through AYN's root service

Both **Thor settings → Run script as Root** and the Android app invoke AYN's built-in `PServerBinder` root service (the same public interface used by tools like [PULSE](https://github.com/keiretrogaming/pulse)).

AYN's settings menu has a critical quirk: **it feeds files line by line to `sh -c`**. In the [lab log](LAB.md#thor-settings-run-script-as-root) the service ran a command of 212 characters whole and did nothing with one of 262 characters or more. Ordinary shell scripts therefore break or execute half-commands if run directly.

To handle this safely:
- **Packed scripts** ([menu_safe.py](../tools/menu_safe.py)) wrap every line at ≤190 bytes. Every line is a `#` comment except a single launcher line carrying a 96-bit SHA-256 prefix of the embedded script body.
- When invoked from `Download/`, the launcher extracts and hashes the `#:` body once and executes the exact verified text in a detached session. Inside `thor-npu-on.sh` the kernel module is decoded to disk and checked against its full SHA-256 hash before it is loaded; `thor-npu-test.sh` checks its entire compressed archive in a private folder before extracting the two expected files.
- These checks protect against mismatched bodies and payloads. A replaced launcher could carry a different digest: verify the full file against an independent trusted source.
- When invoked from the **Android app**, [Work.java](../app/java/thornpu/app/Work.java) verifies all staged private assets against hashes baked into the APK rather than scanning `Download/`. *(See [App Architecture](APP.md).)*

## Hexagon V73 units: testing HVX and HMX independently

The Snapdragon 8 Gen 2 Hexagon V73 compute DSP contains two distinct compute engines—the **HVX vector unit** and the **HMX tensor unit**—and Thor NPU Kit verifies both independently on each device. Because different binned chips may have fully intact NPUs, vector-unit faults, or arbitrary tensor-lane defects, the kit avoids hardcoding one unit's defect shape into its grading rules and instead reports what each Thor actually computes.

![Reference profile from 1 tested AYN Thor comparing the HVX vector unit running exact LSFG motion estimation versus the HMX tensor unit showing exact results up to 16 channels and faults above 16 channels on that unit.](npu-units.svg)

On the **single AYN Thor tested so far**, **the HVX vector unit gave exact results on every input the tests use**, while **the HMX tensor unit got some outputs wrong in layers wider than 16 channels**. The observed output coordinates describe errors in the workload, without establishing a physical defect location:

![Self-test tensor unit readout showing exact 8 and 16 channel layers and six repeatable red fault locations in channels 16 through 31.](images/tensor-fault-grid.png)

### What each self-test workload verifies

The [native supervisor](../selftest/main.c) runs each workload in an isolated child process. Exit codes reflect **frame-generation readiness only** (`0` = pass, `1` = mismatch, `2` = incomplete)—a tensor fault is reported clearly without failing the self-test because LSFG runs strictly on HVX vectors.

| Workload | Source | What it measures | Observed on 1 Thor |
|---|---|---|---|
| **Vector & VTCM** | [exact.c](../selftest/exact.c) | Runs the LSFG engine on synthetic inputs/weights across 3 power corners and compares CRC-32 checksums of 3 output buffers against simulator references. No DLL needed. Matching checksums cover those inputs and outputs. | Exact across all 3 power levels (560M values) |
| **Frame Generation** | [frame.c](../selftest/frame.c) | Uses your `Lossless.dll` to compute 1080p motion (25 repeat checksums + CPU midpoint blend vs. ground truth; passes at >4 dB PSNR over frame repeat) and times 50 frames after 10 warmups at 2×/3×/4×. | **36.6 dB** PSNR (vs. 19.9 dB repeat), 25/25 identical; **11.1 / 19.4 / 27.5 ms** per game frame |
| **Tensor Unit** | [tensor_unit.c](../selftest/tensor_unit.c) | Runs 3 copy convolutions across 2 repeats at 8, 16, 24, and 32 channels via the system QNN 2.0.1 library (spoofing `soc_id` `603`/`604` → `519` inside a private mount namespace so QNN 2.0.1 accepts the chip), recording affected block positions and whether errors repeat identically. | Exact at **8 & 16 ch**; fixed fault locations at **24 ch** (1 in 19,507, 3 of 4,608 places) and **32 ch** (1 in 12,892, 6 of 6,144 places), with **20 of 27 outputs differing between repeats** |

A correctness pass does not guarantee every deadline or measure game latency.

*(The live Upscaling demo and Check QNN run on Qualcomm's QNN 2.52 instead, letting the standalone self-test stay free of proprietary QAIRT libraries while Check QNN tests real upscaling graphs without root. On the 1 tested unit, QNN 2.52 also hit faults in layers wider than 16 channels, with outputs differing between repeats. QuickSRNet Small and Medium also ship as experimental `-guard` layouts leaving channel slots `7, 15, 23, 31` idle—a workaround for that observed defect pattern that was exact on this chip, though another unit may not need it or may have faults in different slots. Check QNN grades every unit strictly from its own measured results and feeds those measurements straight into the Upscaling picker.)*

## Evidence summary and boundaries

All real-device findings so far come from **one rooted AYN Thor** on Android 13 (`Thor_V1.0.0.377_20260206`, SELinux permissive). Restoring that unit's original disabled NPU entry for a test does not reproduce every condition of a factory installation.

| Validation path | Demonstrated | Remaining boundary |
|---|---|---|
| **QEMU kernel suite** | 12/12 cases across 2 virtual CPU configs: creates the device for the exact disabled node and refuses mismatched states/chips. | No Qualcomm DSP driver or firmware execution. |
| **Thor settings menu** (stock disabled boot) | Packed Check, Switch on, and Self-test ran end-to-end on 2026-12-05; cDSP started and passed motion generation. | Ran Check 3 / Test 2; Check 4 / Test 4 ran through the app. |
| **Android app** (stock disabled boot + updates) | App 0.3.2 ran Check 4 → Switch on → Self-test 4 from the disabled NPU state (2026-12-06). Later builds, with the NPU already on, ran the live demos, Check QNN (7 of 10 exact in 0.7.0, 0.8.0, 0.8.1 and 0.8.2), Self-test (0.8.2), Check's freshly made report (mode 664; 0.7.0, 0.8.0, 0.8.1 and 0.8.2), and in `0.9.0` (`vc29`) verified persisted Ask the DSP plus end-to-end opt-in **Contribute** (`201 Created` + `200 Updated` upsert-on-enrichment) through the live Cloudflare intake and quarantine PR sync to `thor-0001`. | The scripts since 0.6.1 (`fresh()`) have run Check and Self-test on hardware; their Switch on script has not yet run from a disabled boot. |
| **DroidDeck game play** ([proposed PR #3674](https://github.com/Droid-Deck/DroidDeck/pull/3674)) | LSFG motion ran on the NPU in Skyrim at 2×, 3× and 4×. In a comparison in which neither path waited for the GPU it saved 2.5 ms of GPU time a game frame at 2× and 4.5 ms at 3×. | Used a separate boot-time enablement; full game session on this kit's runtime activation not yet logged. |

[Full self-test report](../app/test/fixtures/test-report-4.txt) · [App architecture](APP.md) · [Original lab log](LAB.md) · [Compatibility reports](REPORTS.md) · [← Back to Thor NPU Kit](../README.md)
