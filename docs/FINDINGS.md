<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# How It Works: Technical Findings

This page explains why the Snapdragon 8 Gen 2 Hexagon NPU on **AYN Thor** and **AYN Odin2 Portal** is unavailable at boot, how Thor NPU Kit enables it safely in RAM without flashing boot partitions, and what hardware behavior has been proven so far.

## Why the NPU is disabled at boot

The Snapdragon 8 Gen 2 (QCS8550, SKU `QCS_KALAMAP-3-AC`) on every AYN Thor and Odin2 Portal reported so far flags its neural processing block as a **subset part** (`nsp=0x1`, `subset_parts=8000`). Although the base device tree enables the compute DSP and the system ships Qualcomm's driver, signed firmware (`cdsp.mdt`), and reserved memory, the boot chain rewrites `/soc/remoteproc-cdsp@32300000` to `status = "no"`. Linux therefore skips creating the cDSP device on boot.

The flag and observed boot behavior explain why the kit targets this node. Other revisions or firmware builds may carry different flags or faults.

Rather than flashing a modified `vendor_boot` or `dtbo` image, Thor NPU Kit takes a **volatile runtime approach**:

![Stock boot disables remoteproc-cdsp while Thor NPU Kit flips the in-memory status to ok without touching boot partitions.](runtime-activation.svg)

## Runtime activation and safety guards

Every step enforces strict boundaries before touching kernel state:

1. **Hard device identity gate** ([identity.sh](../scripts/identity.sh)) — All three scripts check `ro.product.manufacturer=AYN` and `ro.product.model` in `{"AYN Thor", "Odin2 Portal"}` before writing anything. Any mismatch (including other AYN models such as Odin2, Odin2 Mini, or Thor Lite, or an unreadable property) aborts immediately; Check outputs a single `not-thor` line with no file written. *(Chip IDs like `QCS_KALAMAP` / `soc_id 603` are recorded in the report rather than hard-gated so future hardware revisions still produce diagnostic reports.)*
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

![Diagram of Hexagon V73 HVX vs. HMX units showing an example unit with exact HVX frame generation and >16-channel HMX faults; other Thors test fully exact across all widths or fault on different lanes.](npu-units.svg)

Across the **[live community dataset](https://daniel-h-0.github.io/thor-npu-data/)** (**26 distinct AYN Thors** on `Thor_V1.0.0.377` as of 2026-12-13, all `QCS_KALAMAP-3-AC` with `subset_parts=8000`, all running the same engine build), both units vary from chip to chip:
- **HVX vector unit: 19/26 exact** at all three power corners, with 1080p LSFG bit-identical (`d4dfc9c6`, 25/25, 36.6 dB) on every one of them that ran it. **6/26** (`thor-0010`, `-0016`, `-0019`, `-0020`, `-0021`, `-0023`) got **every** vector-test picture wrong (360 of 360 at each corner), not the same way twice; no unit had some pictures wrong and others right. The test reports whole pictures, not how many values in them differ. On 5 of those 6 the frame test still ran in normal times (11.3–11.7 / 19.6–20.3 / 27.8–29.0 ms) with generated pictures of 32.2–36.8 dB, but sent no repeat count or checksum: the self-test prints one of two lines there ([frame.c](../selftest/frame.c)), and the app up to `0.10.0` read only the one for every repeat the same, so their motion was not the same in all 25 repeats. 4 of the 6 also have tensor faults (3 of them at every width), 2 have an exact tensor unit. The cause is not known.
- **HMX tensor unit: 14/26 exact** at every width (8, 16, 24 and 32 ch). Under the same `subset_parts=8000` flag, **11/26** show distinct fault shapes: 24–32 ch on 4 units, 16–32 ch on 2, 32 ch only on 1, every width on 4. On 1 unit the test did not finish. In Check QNN, on the 14 units that ran it, 10/10 networks passed on 6, 8/10 on 1, 7/10 on 2, 5/10 on 2 and 0/10 on 3 (a network passes ("ok" in the app) when every layer is within one level of the reference arithmetic, every repeat gives the same answer, and its picture is within 0.1 dB of the reference's: close, not bit-exact).
- In the first dataset snapshot (7 units, 2026-12-09), **4/7 units** (`thor-0002`..`thor-0005`) computed copy convolutions **100% exact across all widths (8, 16, 24, and 32 ch)**—and `thor-0005` passed **10/10** of the QNN 2.52 upscalers in Check QNN.
- **3/7 units** showed distinct HMX fault shapes: 32-ch only (`thor-0007`, slot 4), 24 & 32 ch (`thor-0001`, slots 2 & 4, **7/10 passed in Check QNN**), and all widths 8–32 ch (`thor-0006`, slot 7, **0/10 passed in Check QNN**)—yet all three still ran HVX and LSFG 1080p bit-identically (`d4dfc9c6`, 36.6 dB).

Example self-test tensor grid from a unit with >16-channel faults (observed output coordinates describe errors in the workload, without establishing physical die locations):

![Self-test tensor unit readout showing exact 8 and 16 channel layers and six repeatable red fault locations in channels 16 through 31.](images/tensor-fault-grid.png)

### What each self-test workload verifies

The [native supervisor](../selftest/main.c) runs each workload in an isolated child process. Exit codes reflect **frame-generation readiness only** (`0` = pass, `1` = mismatch, `2` = incomplete)—a tensor fault is reported clearly without failing the self-test because LSFG runs strictly on HVX vectors.

| Workload | Source | What it measures | Observed across community Thors (26 units, 2026-12-13) |
|---|---|---|---|
| **Vector & VTCM** | [exact.c](../selftest/exact.c) | Runs the LSFG engine on synthetic inputs/weights across 3 power corners and compares CRC-32 checksums of 3 output buffers against simulator references. No DLL needed. | **19/26 exact** across all 3 power levels (560M values); **6/26** every picture wrong at all 3 levels, differently from run to run; 1 did not finish |
| **Frame Generation** | [frame.c](../selftest/frame.c) | Uses your `Lossless.dll` to compute 1080p motion (25 repeat checksums + CPU midpoint blend vs. ground truth; passes at >4 dB PSNR over frame repeat) and times 50 frames after 10 warmups at 2×/3×/4×. | **17 passed**: **36.6 dB** PSNR (vs. 19.9 dB repeat), 25/25 identical (`d4dfc9c6`), **11.2–12.0 / 19.4–20.8 / 27.6–29.8 ms** per game frame (all within 120 Hz budgets). 5 of the 6 units with vector faults: same times, 32.2–36.8 dB, motion not the same in every repeat (inferred, see above). 2 ran without `Lossless.dll`; 2 did not finish |
| **Tensor Unit** | [tensor_unit.c](../selftest/tensor_unit.c) | Runs 3 copy convolutions across 2 repeats at 8, 16, 24, and 32 channels via the system QNN 2.0.1 library (spoofing `soc_id` `603`/`604` → `519` inside a private mount namespace so QNN 2.0.1 accepts the chip), recording affected block positions and repeat determinism. | **14/26 exact** at 8–32 ch; **11/26 faulted** in distinct lane/width patterns (24–32 ch on 4, 16–32 ch on 2, 32 ch only on 1, all widths on 4; the faults varied between repeats on 10 of the 11); 1 did not finish |

A correctness pass does not guarantee every deadline or measure game latency.

*(The live Upscaling demo and Check QNN run on Qualcomm's QNN 2.52 instead, letting the standalone self-test stay free of proprietary QAIRT libraries while Check QNN tests real upscaling graphs without root. Community QNN results mirror the HMX self-test—ranging from **10/10 passed** on an intact unit to **7/10 passed** with `-guard` layouts on a >16-ch-faulted unit to **0/10 passed** on an all-width slot-7-faulted unit (a network passes ("ok" in the app) when every layer is within one level of the reference arithmetic, every repeat gives the same answer, and its picture is within 0.1 dB of the reference's: close, not bit-exact). QuickSRNet Small and Medium ship optional `-guard` layouts leaving slots `7, 15, 23, 31` idle; Check QNN grades every unit strictly from its own measurements and updates the Upscaling picker automatically.)*

## Evidence summary and boundaries

Initial lab bring-up and live demo profiling came from **one rooted AYN Thor** (`thor-0001`, `Thor_V1.0.0.377`), now corroborated by opt-in community reports on the **[live dataset](https://daniel-h-0.github.io/thor-npu-data/)** (**26 distinct units** as of 2026-12-13, all `Thor_V1.0.0.377` with SELinux permissive, 25 of them with unlocked bootloaders and 1 locked).

| Validation path | Demonstrated | Remaining boundary |
|---|---|---|
| **QEMU kernel suite** | 12/12 cases across 2 virtual CPU configs: creates the device for the exact disabled node and refuses mismatched states/chips. | No Qualcomm DSP driver or firmware execution. |
| **Thor settings menu** (stock disabled boot) | Packed Check, Switch on, and Self-test ran end-to-end on 2026-12-05; cDSP started and passed motion generation. | Ran Check 3 / Test 2; Check 4 / Test 4 ran through the app. |
| **Android app** (stock disabled boot + updates) | `0.3.2` (lab) and `0.9.0` / `0.10.0` (22 stock-disabled community Thors as of 2026-12-13, one of whose self-tests did not finish) completed Check 4 → **Switch on** (`thor_npu.ko` loaded) → Self-test 4 from disabled NPU state. Lab + community `0.9.0` runs also verified live demos, Check QNN (`0/10`, `7/10`, `10/10`), persisted Ask the DSP, and end-to-end **Contribute** submission/upsert to the live CC0 dataset. A community `v0.9.0` source build with the identity gate widened also verified Check (`eligible`, CRC match), **Switch on**, and Self-test (HVX exact, LSFG `11.4/19.8/28.2 ms` / `36.6 dB` / `d4dfc9c6`, HMX exact 8–32 ch) on an **AYN Odin2 Portal** (`Odin2Portal_V1.0.0.338_20260319`, `5.15.123-android13-8`), motivating official Odin2 Portal support in `0.10.0`. The first Portal report from the app (`odin2_portal-0028`, `0.10.0`, 2026-12-13; same firmware) shows the opposite: every vector picture wrong at all 3 speeds, a generated LSFG picture of 21.9 dB (below the pass mark), and HMX wrong at all widths. Whether the two came from the same unit is not known. | All 26 Thor units reported so far run `Thor_V1.0.0.377` with SELinux permissive, 25 of them with unlocked bootloaders and 1 locked; other firmware versions and Check QNN on an Odin2 Portal remain to be logged in the live dataset (the first Portal self-test from the app is there). |
| **DroidDeck game play** ([PR #3674](https://github.com/Droid-Deck/DroidDeck/pull/3674)) | LSFG motion ran on the NPU in Skyrim at 2×, 3× and 4×, saving 2.5 ms/frame of GPU time at 2× and 4.5 ms/frame at 3× when neither path waited for the GPU. | Used a separate boot-time enablement; full game session on this kit's runtime activation not yet logged. |

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Full self-test fixture](../app/test/fixtures/test-report-4.txt) · [App architecture](APP.md) · [Lab archive](LAB.md) · [Lab compatibility log](REPORTS.md) · [← Back to Thor NPU Kit](../README.md)
