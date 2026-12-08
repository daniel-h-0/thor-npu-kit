<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# How the kit enables and tests the NPU

## Evidence at a glance

All hardware observations here come from **one rooted AYN Thor** running Android 13, firmware `Thor_V1.0.0.377_20260206`, SELinux permissive. Restoring that unit’s original disabled NPU entry for a test does not reproduce every condition of a factory installation.

| Path | What was demonstrated | Boundary |
|---|---|---|
| Kernel module in QEMU | Two CPU configurations, six cases each. The module created a device for the expected disabled node and refused incompatible conditions. | No Qualcomm driver or processor execution. |
| Thor settings, original disabled node | The owner ran packed Check, Switch on and Self-test in order (2026-12-05). The processor started and generated motion. | Check 3 and test 2 at the time. Check 4 and test 4 ran later through the app (next row). |
| Kit app, original disabled node | App 0.3.2 ran Check 4 (eligible), Switch on and Self-test 4 in order through the built-in root service (2026-12-06). The processor started; frame generation passed, the tensor unit showed its known fault. Check and Self-test also ran with the processor already running. | The app runs the same packed scripts as the menu, byte for byte. The identity gate (app 0.4.2) also ran on this Thor; the scripts since 0.6.1, whose reports are made anew, ran Check in app 0.7.0 (2026-12-08, the report as designed); their Switch on and Self-test have not yet. |
| DroidDeck game integration | LSFG motion ran on the NPU in Skyrim at 2×, 3× and 4×. | Separate host integration and boot configuration. No game session established with this kit’s runtime activation. |

[Original experiment log](LAB.md) · [Compatibility reports](REPORTS.md) · [DroidDeck PR #3674](https://github.com/Droid-Deck/DroidDeck/pull/3674)

## Why the processor is unavailable at boot

The unit identifies as QCS8550, SKU `QCS_KALAMAP-3-AC`. Its chip information marks the neural processing block as a subset part (`nsp=0x1`, `subset_parts=8000`). The base device tree enables the compute DSP. The boot chain changes the status of `/soc/remoteproc-cdsp@32300000` to `no`. Linux then skips creating that device despite the driver, signed firmware and reserved memory being present.

The flag and observed boot behavior explain why the kit targets this node. Other devices may have different flags or faults. The original investigation also used a modified boot image to bypass the node lookup. The distributed source here takes a runtime approach.

## Activation and failure handling

**Only on an AYN Thor.** Every script first checks AYN's own maker and model properties ([identity.sh](../scripts/identity.sh)): `ro.product.manufacturer` must be `AYN` and `ro.product.model` `AYN Thor`. Anything else, an unread property too, and all three stop before they write anything: the check answers `not-thor` on its one line of output with no report, and Switch on and Self-test stop before their lock, report or payload. The chip's own fields (QCS_KALAMAP, soc_id 603) are reported, not required: they are known from one unit only.

[Check and activation](../scripts/preflight.sh) separate the device-tree status, the matching remote processor’s state and the kernel checks. Vendor module CRCs are evidence of interface compatibility. The loader makes the final decision. A registered offline processor skips the module-loading checks. An unreadable prerequisite cannot grant eligibility.

[Switch on](../scripts/thor-npu-on.in.sh) refuses while Android is still starting (`sys.boot_completed` not yet 1). Then it waits for the vendor loader helper to finish and for at least 120 seconds of uptime. The helper waited about 61 seconds on the tested boot. Creating the device too early could let that helper race the kit’s recovery setup.

The script records the boot ID under `/data/local/thor-npu`, disables crash-dump mode and verifies both before requesting a module load. The [module](../module/thor_npu.c) requires the expected path, compatible string and exact disabled status. It redirects the in-memory status to `ok`, asks Linux to create the device and restores the pointer on creation failure. After success the module remains resident to keep that pointer valid. The script verifies processor recovery before requesting a start.

**Limits.** The module encodes an Android 13 5.15 kernel layout. Its `__cfi_check` entry is a compatibility stub and does not validate indirect calls. Loader success and the [ELF tests](../tests/test_module.py) check compatibility only. The startup guards reduce known risks. A refused start can still cause a kernel restart. Crash-dump mode can remain changed until reboot. An unexpected reboot after an attempt triggers a warning on the next run. Earlier unexplained restarts happened during separate NPU work.

## How the scripts run

The menu and the app both run the scripts through AYN's built-in root service, a path for apps that is already publicly known and used by other apps, such as [PULSE](https://github.com/keiretrogaming/pulse). Thor settings sends each picked line as a separate root command. The [packer](../tools/menu_safe.py) caps packed lines at 190 bytes. A single launcher searches the primary user’s Download folder for a script body matching a 96-bit SHA-256 prefix. It runs the same text it checked. The activation body verifies the module, and test 4 verifies the entire compressed archive in a private folder before extracting the two expected files.

These checks protect against mismatched bodies and payloads. A replaced launcher could carry a different digest. Verify the full file against an independent trusted source. The app instead verifies its private assets against hashes built into the APK. [App architecture](APP.md)

## What the tests measure

- [Vector and fast memory](../selftest/exact.c) — Synthetic weights and computed input frames exercise the LSFG engine. The test compares CRC-32 checksums of three output buffers with simulator references at three requested power settings. It needs no DLL. Matching checksums cover those inputs and outputs.
- [Frame generation](../selftest/frame.c) — With the owner’s DLL, the test computes 1080p motion, compares 25 motion checksums and blends a midpoint on the CPU. The picture passes when its PSNR improves by more than 4 dB over repeating the old frame. Each mode measures 50 input frames after ten warmups. A 3× input interval includes two motion estimates. A correctness pass does not guarantee every deadline or measure game latency.
- [Tensor unit](../selftest/tensor_unit.c) — Three copy convolutions at 8, 16, 24 and 32 channels check byte values against the preceding layer’s actual output. The tested unit matched at 8 and 16, with repeatable error locations at 24 and 32. This result covers these operations only. The LSFG motion engine uses the vector unit.

The tensor test uses the system QNN library. The original QNN 2.0.1 build did not recognize chip ID 603. A private mount namespace presents ID 519 to each test child on IDs 603 or 604. ID 604 has no hardware confirmation here. The observed output coordinates describe errors in the workload, without establishing a physical defect location.

The [native supervisor](../selftest/main.c) isolates tests in separate processes. Version 4 distinguishes incomplete execution from a measured mismatch. The exit code is about frame generation's parts only: 0 means they passed, 1 means a wrong result in them and 2 means they were not fully tested. The tensor unit's result is reported, but never sets the exit code, because frame generation does not use that unit. A missing optional DLL skips the picture test. Read the per-mode timing records separately.

[Example report](../app/test/fixtures/test-report-4.txt) · [Build and tests](BUILD.md) · [Project overview](../README.md)
