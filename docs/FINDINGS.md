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

Across the **[live community dataset](https://daniel-h-0.github.io/thor-npu-data/)** (**64 distinct AYN Thors** as of 2026-12-18: 60 on `Thor_V1.0.0.377`, 3 on `.492`, 1 on `.293`; all `QCS_KALAMAP-3-AC` with `subset_parts=8000` and SELinux permissive; 62 unlocked, 2 locked), both units vary from chip to chip:
- **HVX vector unit: 46/64 exact** at all three power corners (560M values), with 1080p LSFG bit-identical (`d4dfc9c6`, 25/25, 36.6 dB) on the 40 that completed with a DLL. **18/64 faulted**: 17 got all three corners wrong and 1 (`thor-0008`) recorded no corner breakdown. On 12 of the 18, the frame test still produced timed pictures of `32.0–36.8 dB` (`11.2–11.7 / 19.4–20.3 / 27.6–29.0 ms`); `thor-0035` matched 25/25 at `46c00fed` (`36.6 dB`), `thor-0045` matched 1/25 at `9935addf` (`35.6 dB`), and the other 10 omitted repeat counts and checksums (pre-`0.11.0` apps parsed only the identical-repeat line from [frame.c](../selftest/frame.c)). The cause is not known.
- **HMX tensor unit: 32/64 exact** at every width (8, 16, 24, and 32 ch). **30/64 faulted**: 24–32 ch on 11, 8–32 ch on 11, 16–32 ch on 6, 32 ch only on 1, and 24 ch only on 1 (faults varied between repeats on 22, repeated identically on 5, and mixed across widths on 3). **2/64** were `partial` (8 ch failed or crashed). HVX and HMX vary independently: 27/64 were exact on both, 18 with exact HVX had HMX faults and 1 was partial, and 5 with HVX faults had exact HMX. In Check QNN across **27** Thors: **10/10** ok on 10, **8/10** on 1, **7/10** on 2, **5/10** on 3, and **0/10** on 11 *(a network passes when every layer is within one level of reference, repeats match, and its picture is within 0.1 dB of reference: close, not bit-exact)*.
- In the first dataset snapshot (7 units, 2026-12-09), **4/7 units** (`thor-0002`..`thor-0005`) computed copy convolutions **100% exact across all widths (8, 16, 24, and 32 ch)**—and `thor-0005` passed **10/10** of the QNN 2.52 upscalers in Check QNN.
- **3/7 units** showed distinct HMX fault shapes: 32-ch only (`thor-0007`, slot 4), 24 & 32 ch (`thor-0001`, slots 2 & 4, **7/10 passed in Check QNN**), and all widths 8–32 ch (`thor-0006`, slot 7, **0/10 passed in Check QNN**)—yet all three still ran HVX and LSFG 1080p bit-identically (`d4dfc9c6`, 36.6 dB).

Example self-test tensor grid from a unit with >16-channel faults (observed output coordinates describe errors in the workload, without establishing physical die locations):

![Self-test tensor unit readout showing exact 8 and 16 channel layers and six repeatable red fault locations in channels 16 through 31.](images/tensor-fault-grid.png)

### What each self-test workload verifies

The [native supervisor](../selftest/main.c) runs each workload in an isolated child process. Exit codes reflect **frame-generation readiness only** (`0` = pass, `1` = mismatch, `2` = incomplete)—a tensor fault is reported clearly without failing the self-test because LSFG runs strictly on HVX vectors.

| Workload | Source | What it measures | Observed across community Thors (64 units, 2026-12-18) |
|---|---|---|---|
| **Vector & VTCM** | [exact.c](../selftest/exact.c) | Runs the LSFG engine on synthetic inputs/weights across 3 power corners and compares CRC-32 checksums of 3 output buffers against simulator references. No DLL needed. | **46/64 exact** across all 3 power levels (560M values); **18/64 faulted** (17 wrong at all 3 corners, 1 with no corner breakdown) |
| **Frame Generation** | [frame.c](../selftest/frame.c) | Uses your `Lossless.dll` to compute 1080p motion (25 repeat checksums + CPU midpoint blend vs. ground truth; passes at >4 dB PSNR over frame repeat) and times 50 frames after 10 warmups at 2×/3×/4×. | **40 passed**: **36.6 dB** PSNR (vs. 19.9 dB repeat), 25/25 (`d4dfc9c6`), **11.1–12.0 / 19.3–20.8 / 27.5–29.8 ms** per game frame. **12** vector-fault units produced timed pictures (**32.0–36.8 dB**; see above). 6 ran without `Lossless.dll`, 4 incomplete, 2 failed without timings |
| **Tensor Unit** | [tensor_unit.c](../selftest/tensor_unit.c) | Runs 3 copy convolutions across 2 repeats at 8, 16, 24, and 32 channels via the system QNN 2.0.1 library (spoofing `soc_id` `603`/`604` → `519` inside a private mount namespace so QNN 2.0.1 accepts the chip), recording affected block positions and repeat determinism. | **32/64 exact** at 8–32 ch; **30/64 faulted** (24–32 ch on 11, 8–32 ch on 11, 16–32 ch on 6, 32 ch on 1, 24 ch on 1; varied on 22, same on 5, mixed on 3); **2/64 partial** (8 ch failed/crashed) |

A correctness pass does not guarantee every deadline or measure game latency.

*(The live Upscaling demo and Check QNN run on Qualcomm's QNN 2.52 instead, letting the standalone self-test stay free of proprietary QAIRT libraries while Check QNN tests real upscaling graphs without root. Community QNN results mirror the HMX self-test—ranging from **10/10 passed** on an intact unit to **7/10 passed** with `-guard` layouts on a >16-ch-faulted unit to **0/10 passed** on an all-width slot-7-faulted unit (a network passes ("ok" in the app) when every layer is within one level of the reference arithmetic, every repeat gives the same answer, and its picture is within 0.1 dB of the reference's: close, not bit-exact). QuickSRNet Small and Medium ship optional `-guard` layouts leaving slots `7, 15, 23, 31` idle; Check QNN grades every unit strictly from its own measurements and updates the Upscaling picker automatically.)*

## Evidence summary and boundaries

Initial lab bring-up and live demo profiling came from **one rooted AYN Thor** (`thor-0001`, `Thor_V1.0.0.377`), now corroborated by opt-in community reports on the **[live dataset](https://daniel-h-0.github.io/thor-npu-data/)** (**64 distinct AYN Thors** and **5 Odin2 Portals** as of 2026-12-18; all SELinux permissive).

| Validation path | Demonstrated | Remaining boundary |
|---|---|---|
| **QEMU kernel suite** | 12/12 cases across 2 virtual CPU configs: creates the device for the exact disabled node and refuses mismatched states/chips. | No Qualcomm DSP driver or firmware execution. |
| **Thor settings menu** (stock disabled boot) | Packed Check, Switch on, and Self-test ran end-to-end on 2026-12-05; cDSP started and passed motion generation. | Ran Check 3 / Test 2; Check 4 / Test 4 ran through the app. |
| **Android app** (stock disabled boot + updates) | 63/64 Thor reports recorded `switch_on` `on` (59 started `eligible`, 5 already `running`; 62 unlocked, 2 locked; 60 on `.377`, 3 on `.492`, 1 on `.293`) and 27 ran Check QNN (`10/10` on 10, `0/10` on 11). On **AYN Odin2 Portal** (support added in `0.10.0`), 5 dataset units (4 on `.338`, 1 on `.457`, all unlocked and `eligible` → `on`) all faulted on HVX; 4 faulted on HMX (8–32 ch), 1 was exact, and 1 ran Check QNN (`0/10`). Separately, an earlier community `v0.9.0` source build with the identity gate widened reported exact HVX, exact HMX, and `36.6 dB` / `d4dfc9c6` 25/25 LSFG. | All reported Thors and Portals ran SELinux permissive. Only 1 Thor report on `.293` and 3 on `.492` exist, and only 1 Odin2 Portal Check QNN result is logged so far. |
| **DroidDeck game play** ([PR #3674](https://github.com/Droid-Deck/DroidDeck/pull/3674)) | LSFG motion ran on the NPU in Skyrim at 2×, 3× and 4×, saving 2.5 ms/frame of GPU time at 2× and 4.5 ms/frame at 3× when neither path waited for the GPU. | Used a separate boot-time enablement; full game session on this kit's runtime activation not yet logged. |

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Full self-test fixture](../app/test/fixtures/test-report-4.txt) · [App architecture](APP.md) · [Lab archive](LAB.md) · [Lab compatibility log](REPORTS.md) · [← Back to Thor NPU Kit](../README.md)
