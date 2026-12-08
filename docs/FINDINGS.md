<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# How It Works: Technical Findings

This page explains why the AYN Thor's Hexagon NPU is unavailable at boot, how Thor NPU Kit enables it safely in RAM without flashing boot partitions, and what hardware behavior has been proven so far.

## Why the NPU is disabled at boot

The Snapdragon 8 Gen 2 (QCS8550, SKU `QCS_KALAMAP-3-AC`) on the tested Thor reports its neural processing block as a partially fused **subset part** (`nsp=0x1`, `subset_parts=8000`). Although the base device tree enables the compute DSP and the system ships Qualcomm's driver, signed firmware (`cdsp.mdt`), and reserved memory, the boot chain rewrites `/soc/remoteproc-cdsp@32300000` to `status = "no"`. Linux therefore skips creating the cDSP device on boot.

Rather than flashing a modified `vendor_boot` or `dtbo` image, Thor NPU Kit takes a **volatile runtime approach**:

![Stock boot disables remoteproc-cdsp while Thor NPU Kit flips the in-memory status to ok without touching boot partitions.](runtime-activation.svg)

## Runtime activation and safety guards

Every step enforces strict boundaries before touching kernel state:

1. **Hard device identity gate** ([identity.sh](../scripts/identity.sh)) — All three scripts check `ro.product.manufacturer=AYN` and `ro.product.model=AYN Thor` before writing anything. Any mismatch (or unreadable property) aborts immediately; Check outputs a single `not-thor` line with no file written. *(Chip IDs like `QCS_KALAMAP` / `soc_id 603` are logged for telemetry, not required, since they are confirmed on only one unit so far.)*
2. **Shared preflight** ([preflight.sh](../scripts/preflight.sh)) — Independently validates device-tree status, remoteproc state, SELinux mode, and kernel symbol CRCs against vendor modules. If the cDSP is already registered (`offline`), module checks are skipped. Unreadable prerequisites always fail closed.
3. **Boot-race protection** ([thor-npu-on.in.sh](../scripts/thor-npu-on.in.sh)) — Refuses to run before `sys.boot_completed=1`, waits for Qualcomm's vendor cDSP loader helper to finish (observed ~61 s on a stock boot), and enforces a **120-second uptime floor**. Creating the device too early could let the vendor loader race ahead of recovery setup.
4. **Crash-guard marker** — Records the boot ID under `/data/local/thor-npu` and disables crash-dump mode (verifying both) before loading the module, so a failed start reboots instead of hanging on a dump screen and flags a warning on the next run.
5. **Minimal in-memory patch** ([thor_npu.c](../module/thor_npu.c)) — Verifies the exact node path, `compatible` string, and `status = "no"`, redirects the in-memory status pointer to `"ok"`, and asks Linux to instantiate the platform device. If device creation fails, the pointer is restored cleanly. On success, the module stays resident to keep the pointer valid until reboot, and the script enables remoteproc recovery before starting the DSP.

> [!WARNING]
> **Known kernel limits:**
> - `thor_npu.ko` targets the Android 13 Linux 5.15 ABI; its `__cfi_check` symbol is a compatibility stub and does not validate indirect calls.
> - A refused cDSP firmware start can panic and reboot this kernel. Three unexplained reboots occurred during earlier NPU testing; their root cause remains unknown.
> - Crash-dump mode remains modified until reboot, and activating the NPU clears automatically on restart.

## How scripts run safely through AYN's root service

Both **Thor settings → Run script as Root** and the Android app invoke AYN's built-in `PServerBinder` root service (the same public interface used by tools like [PULSE](https://github.com/keiretrogaming/pulse)).

AYN's settings menu has a critical quirk: **it feeds files line by line to `sh -c`**, and commands longer than ~212 bytes are silently ignored (or crash the service if very long). Ordinary shell scripts therefore break or execute half-commands if run directly.

To handle this safely:
- **Packed scripts** ([menu_safe.py](../tools/menu_safe.py)) wrap every line at ≤190 bytes. Every line is a `#` comment except a single launcher line carrying a 96-bit SHA-256 prefix of the embedded script body.
- When invoked from `Download/`, the launcher extracts and hashes the `#:` body once and executes the exact verified text in a detached session. Payloads inside `thor-npu-on.sh` (the kernel module) and `thor-npu-test.sh` (the compressed self-test archive) are verified against full SHA-256 hashes before extraction.
- When invoked from the **Android app**, [Work.java](../app/java/thornpu/app/Work.java) verifies all staged private assets against hashes baked into the APK rather than scanning `Download/`. *(See [App Architecture](APP.md).)*

## Hexagon V73 units: why Frame Generation passes while >16-channel AI models fault

The Snapdragon 8 Gen 2 Hexagon V73 compute DSP contains two distinct compute engines, and the self-test exercises both independently:

![Comparison of the HVX vector unit running exact LSFG motion estimation versus the HMX tensor unit showing exact results up to 16 channels and fixed-lane faults above 16 channels.](npu-units.svg)

On the tested AYN Thor, **the HVX vector unit is completely intact** while **the HMX tensor unit has a repeatable fixed-lane defect above 16 output channels**:

![Self-test tensor unit readout showing exact 8 and 16 channel layers and six repeatable red fault locations in channels 16 through 31.](images/tensor-fault-grid.png)

### What each self-test workload verifies

The [native supervisor](../selftest/main.c) runs each workload in an isolated child process. Exit codes reflect **frame-generation readiness only** (`0` = pass, `1` = mismatch, `2` = incomplete)—a tensor fault is reported clearly without failing the self-test because LSFG runs strictly on HVX vectors.

| Workload | Source | What it measures | Observed on 1 Thor |
|---|---|---|---|
| **Vector & VTCM** | [exact.c](../selftest/exact.c) | Runs the LSFG engine on synthetic inputs/weights across 3 power corners and compares CRC-32 checksums of 3 output buffers against simulator references. No DLL needed. | Exact across all 3 power levels (560M values) |
| **Frame Generation** | [frame.c](../selftest/frame.c) | Uses your `Lossless.dll` to compute 1080p motion (25 repeat checksums + CPU midpoint blend vs. ground truth; passes at >4 dB PSNR over frame repeat) and times 50 frames after 10 warmups at 2×/3×/4×. | **36.6 dB** PSNR (vs. 19.9 dB repeat), 25/25 identical; **11.1 / 19.4 / 27.5 ms** per game frame |
| **Tensor Unit** | [tensor_unit.c](../selftest/tensor_unit.c) | Runs 3 copy convolutions at 8, 16, 24, and 32 channels via the system QNN 2.0.1 library (spoofing `soc_id` `603`/`604` → `519` inside a private mount namespace so QNN 2.0.1 accepts the chip). | Exact at **8 & 16 ch**; repeatable errors (~1 in 12,800) at **24 & 32 ch** in fixed channel slots |

*(In the live Upscaling demo and Check QNN, networks wider than 16 channels ship with `-guard` layouts that leave faulty channel lanes 7, 15, 23, and 31 idle—producing exact outputs on this chip.)*

## Evidence summary and boundaries

All real-device findings so far come from **one rooted AYN Thor** on Android 13 (`Thor_V1.0.0.377_20260206`, SELinux permissive).

| Validation path | Demonstrated | Remaining boundary |
|---|---|---|
| **QEMU kernel suite** | 12/12 cases across 2 virtual CPU configs: creates the device for the exact disabled node and refuses mismatched states/chips. | No Qualcomm DSP driver or firmware execution. |
| **Thor settings menu** (stock disabled boot) | Packed Check, Switch on, and Self-test ran end-to-end on 2026-12-05; cDSP started and passed motion generation. | Ran Check 3 / Test 2; Check 4 / Test 4 ran through the app. |
| **Android app** (stock disabled boot + updates) | App 0.3.2 ran Check 4 → Switch on → Self-test 4 from the disabled NPU state (2026-12-06); 0.7.x–0.8.1 verified live demos, Check QNN (7/10 exact), and fresh 664 report creation. | Post-0.6.1 `fresh()` Switch on and Self-test scripts haven't re-run from a cold disabled boot yet. |
| **DroidDeck game play** ([PR #3674](https://github.com/Droid-Deck/DroidDeck/pull/3674)) | LSFG motion offloaded to the NPU in Skyrim at 2×, 3×, and 4×, saving 2.5–4.5 ms GPU time/frame. | Used a separate boot-time enablement; full game session on this kit's runtime activation not yet logged. |

[Full self-test report](../app/test/fixtures/test-report-4.txt) · [App architecture](APP.md) · [Original lab log](LAB.md) · [Compatibility reports](REPORTS.md) · [← Back to Thor NPU Kit](../README.md)
