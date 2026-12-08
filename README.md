<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Thor NPU Kit

**Unlock, verify, and benchmark the AYN Thor's dormant Snapdragon 8 Gen 2 Hexagon NPU at runtime—with no boot-partition flashing.**

> **Status:** Experimental · **Release `0.8.2`** · Snapdragon 8 Gen 2 AYN Thor only *(not Thor Lite)* · Verified on 1 rooted unit (`Thor_V1.0.0.377`)

[Use the App](app/README.md) · [Check Compatibility](docs/VOLUNTEERS.md) · [How It Works](docs/FINDINGS.md) · [Build from Source](docs/BUILD.md) · [Releases](#releases)

---

## Why unlock the NPU?

The Snapdragon 8 Gen 2 inside the tested AYN Thor has a **Hexagon V73 NPU**, disabled at every boot because the chip flags that block as a "subset part" (`subset_parts=8000`). Enabling it lets host apps offload heavy post-processing off the Adreno GPU:

![In a game, the GPU prepares frame inputs, the Hexagon NPU estimates motion, and the GPU blends and presents the generated frame.](docs/motion.svg)

- **GPU time saved in a game:** In [DroidDeck's proposed NPU LSFG integration (#3674)](https://github.com/Droid-Deck/DroidDeck/pull/3674), offloading Lossless Scaling frame generation (LSFG) motion estimation to the NPU saved **2.5 ms/frame of GPU time at 2×** and **4.5 ms/frame at 3×** in a Skyrim comparison in which neither path waited for the GPU before showing a frame ([#3688](https://github.com/Droid-Deck/DroidDeck/pull/3688)). The same branch displayed **120 fps** in Skyrim's menu at 2×, 3× and 4×. *(Measured on a modified Thor with specific compositor settings; frame generation can add latency.)*
- **Neural upscaling too:** Quantized 8-bit super-resolution models (ArtCNN, FSRCNNX, SESR, slot-masked QuickSRNet) run on the same NPU in **1.7–5.2 ms** at 540p→1080p *(measured on 1 Thor; in-app **Check QNN** verifies which models are exact on your unit)*.
- **What this kit does (and doesn't do):** Thor NPU Kit **enables, verifies, and demos** the processor on your handheld. Games themselves still need a host app integrating [lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon) or another compatible engine—installing this kit alone does not modify any games.

---

## Inside the Android app

Designed for the AYN Thor's dual screens (with automatic single-screen fallback), the app walks through compatibility checking, volatile activation, self-testing, live NPU demos, and optional anonymized result submission—requesting only Android's `INTERNET` permission (used solely when you explicitly submit on the **Contribute** tab).

![Thor NPU Kit across both AYN Thor screens: self-test results and 120 Hz timing bars on the upper screen, setup steps on the lower screen.](docs/images/app-dual-screen.png)

| Feature | What it does |
|---|---|
| **1 · Check** | Read-only scan of firmware, kernel symbol CRCs, chip flags, and cDSP state. Writes a compatibility report. |
| **2 · Switch on** | Starts the compute DSP (cDSP), loading a minimal runtime module (`thor_npu.ko`) if needed to enable it in RAM—boot partitions stay untouched. A restart clears the activation; the module file, boot markers and reports stay on disk. |
| **3 · Self-test** | Tests the HVX vector unit and HMX tensor unit independently. Add your own `Lossless.dll` to test 1080p LSFG motion accuracy and 120 Hz timing budgets. |
| **Live demos** | Real-time **Frame generation** (2×/3×/4× with a live NPU readout) and **Neural upscaling** (10 models, split view, 2× zoom, per-model status from your unit's **Check QNN**). |
| **This device** | Rootless chip & FastRPC DSP query (works on any arm64 Android 12+ device) plus persisted in-app **Check QNN** verification on the Thor. |
| **Contribute** | Strictly opt-in submission of an anonymized summary (Check + whichever HVX/LSFG/HMX/DSP/QNN benchmarks you ran) to the public CC0 dataset, with full JSON preview before sending. See [Privacy & Dataset Policy](docs/PRIVACY.md). |

*Prefer not to use the app?* The exact same three packed scripts can be exported (**Settings → Save to Download**) or built standalone and run through **Thor settings → Run script as Root**. See the [App Guide](app/README.md) or [Volunteer Check Guide](docs/VOLUNTEERS.md).

---

## How it works (without flashing)

On a stock boot, the boot chain, because of the chip's subset flag (`subset_parts=8000`), marks `/soc/remoteproc-cdsp@32300000` as `status = "no"`, so Linux skips creating the device even though Qualcomm's driver and signed firmware (`cdsp.mdt`) are already on disk. Thor NPU Kit flips that status in RAM after Android finishes booting:

![Stock boot disables remoteproc-cdsp; Thor NPU Kit flips the in-memory status to ok so Qualcomm's driver loads signed cdsp.mdt without flashing boot partitions.](docs/runtime-activation.svg)

Read the deep dive in **[How It Works: Technical Findings](docs/FINDINGS.md)** and **[App Architecture](docs/APP.md)**.

---

## Before you run anything

> [!WARNING]
> **Read these prerequisites and security trade-offs first.**
>
> - **SELinux permissive is required (`Force SELinux` off):** The kit activates the NPU via AYN's built-in root service (the same service behind **Thor settings → Run script as Root**, also used by tools like [PULSE](https://github.com/keiretrogaming/pulse)). Turning **Force SELinux** on blocks the kit; leaving it off reduces Android's system isolation because **any installed app can ask that service to run commands as root without requesting permissions** ([verified in the lab log](docs/LAB.md#an-installed-app-can-use-the-same-root-service-2026-12-05-2254z)). **Install only apps you trust** while Force SELinux is off.
> - **Save your work before switching on:** A refused cDSP firmware start can panic and reboot the Thor. Three unexpected restarts occurred during earlier NPU experiments (cause unknown). Activation clears on every reboot; the module file, boot markers and reports can remain.
> - **Only use packed scripts:** Raw files in [scripts/](scripts/) are build inputs—running them directly in Thor settings executes individual lines as root. Always use the app, **Settings → Save to Download**, or [build a packed check](docs/BUILD.md#standalone-check).
> - **AYN Thor (Snapdragon 8 Gen 2) only:** Every script and the app gate strictly on `AYN` / `AYN Thor` ([identity.sh](scripts/identity.sh)). Off a Thor, the app asks for no root and keeps steps/demos disabled; scripts refuse immediately (`not-thor`) without writing anything.
> - **Chips can differ—measure your own unit:** The single Thor tested so far flags a partially functional NPU: its vector unit was exact in every test, while its tensor unit miscomputed some outputs in layers wider than 16 channels. Other Thors may have intact NPUs, different faulty tensor lanes, vector-unit faults, or a cDSP that refuses to start. A passing **Check** predicts compatibility only; run **Self-test** and **Check QNN** to measure your chip's actual arithmetic.

---

## Measured results (1 AYN Thor)

All hardware numbers below come from one rooted AYN Thor (`Thor_V1.0.0.377`, Android 13, SELinux permissive). Both the settings menu (2026-12-05) and the Android app (2026-12-06) completed the full cold-start unlock from the stock disabled NPU state.

![Reference profile from 1 tested AYN Thor: HVX vector unit runs LSFG frame generation within 120 Hz budgets while the HMX tensor unit is exact up to 16 channels and faults above 16 channels on that unit; other Thors may differ.](docs/npu-units.svg)

| Workload | Result on tested Thor |
|---|---|
| **Vector & VTCM exactness** | Matched simulator reference checksums across all 3 power levels (560M values) |
| **1080p LSFG motion (NPU time/frame)** | **11.1 ms** (2× / 16.7 ms budget) · **19.4 ms** (3× / 25.0 ms) · **27.5 ms** (4× / 33.3 ms) *(excludes CPU blend)* |
| **Generated midpoint quality** | **36.6 dB PSNR** vs. ground truth (compared to **19.9 dB** repeating the previous frame); 25/25 runs identical |
| **Tensor copy convolutions (HMX)** | Exact at **8 & 16 channels**; mismatches in the same few places at **24 & 32 channels** *(LSFG uses HVX vectors, not HMX)* |
| **In-app Check QNN (10 models)** | **7/10 exact** (all five ≤16-ch models + both guarded QuickSRNet layouts; raw 32/64-ch QuickSRNet hit the >16-ch fault) |

[Full self-test report](app/test/fixtures/test-report-4.txt) · [Technical findings](docs/FINDINGS.md) · [Compatibility reports](docs/REPORTS.md) · [Lab log](docs/LAB.md)

---

## Releases

Download signed APKs from the **[GitHub Releases page](https://github.com/daniel-h-0/thor-npu-kit/releases)** (`0.8.2`; first public release: `0.8.1`).

Every official release APK is signed with one release key. Verify any downloaded APK before installing:

```sh
apksigner verify --print-certs thor-npu-0.8.2.apk
```

Confirm the **sole** signer certificate SHA-256 matches:

- **Hex (`apksigner`):** `18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23`
- **Colon-separated (`keytool`):** `18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23`

An APK carrying any other certificate did not come from this project's releases. See [Release Key](docs/BUILD.md#release-key) for signing details.

---

## Contributing & documentation map

| Document | Audience |
|---|---|
| [app/README.md](app/README.md) | End users: installing, dual-screen controls, demos, troubleshooting |
| [docs/VOLUNTEERS.md](docs/VOLUNTEERS.md) | Thor owners running the standalone read-only check |
| [docs/FINDINGS.md](docs/FINDINGS.md) | Technical overview: device tree, runtime module, HVX/HMX findings |
| [docs/APP.md](docs/APP.md) | App internals: integrity checks, IPC, `:probe` isolation |
| [docs/BUILD.md](docs/BUILD.md) | Building check scripts, APKs, `-Qairt` bundles, and running test suites |
| [docs/REPORTS.md](docs/REPORTS.md) & [docs/LAB.md](docs/LAB.md) | Recorded compatibility matrix & original experiment archive |
| [docs/PRIVACY.md](docs/PRIVACY.md) & [intake/README.md](intake/README.md) | Anonymization rules, duplicate-prevention hash, CC0 public dataset & Cloudflare Worker intake |

Contributions follow each area's licence below. Any new file packaged into the APK must also be declared in [app/licenses/index](app/licenses/index) (enforced by CI).

---

## Licences & third-party components

Thor NPU Kit is an independent open-source project, unaffiliated with AYN, Qualcomm, or Lossless Scaling. No `Lossless.dll` and no Qualcomm binaries or SDK files are stored in this repository.

| Component | Licence | Notes |
|---|---|---|
| [module/](module/) (kernel module) | [GPL-2.0](LICENSES/GPL-2.0.txt) | Not covered by the GPL-3 section 7 permission below |
| [app/](app/), [demo/](demo/), [selftest/](selftest/), [scripts/](scripts/), [tools/](tools/), [tests/](tests/), [schema/](schema/), [intake/](intake/), `.github/`, top-level files | [GPL-3.0-or-later](LICENSES/GPL-3.0.txt) + **Section 7 permission** | Copyright the Thor NPU Kit contributors; matches external [lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon) |
| [docs/](docs/) (documentation, diagrams, screenshots) | [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt) | Copyright the Thor NPU Kit contributors |
| `demo/nets/fsrcnnx-16-0-4-1.net` & shader | [LGPL-3.0-or-later](LICENSES/LGPL-3.0.txt) | FSRCNNX 16-0-4-1 by igv (quantized to 8-bit) |
| `demo/nets/artcnn-c4f16.net` & shader | [MIT](LICENSES/ArtCNN-MIT.txt) | ArtCNN C4F16 by Joao Chrisostomo & Kacper Michajłow (quantized to 8-bit) |
| `demo/nets/sesr-*.net`, `quicksrnet-*.net` | [BSD-3-Clause](LICENSES/aimet-model-zoo-BSD-3-Clause.txt) | © 2022 Qualcomm Innovation Center, Inc. (AIMET model zoo; luminance-folded & requantized, incl. guarded S/M) |
| **QNN runtime (`-Qairt` builds)**: 4 QAIRT 2.52 libraries | Qualcomm AI Stack License | Not in this repository. An APK built with `-Qairt` from a QAIRT 2.52 SDK carries them, as official release APKs do, with Qualcomm's licence and notice beside them (`assets/licenses/QAIRT-LICENSE.pdf`, `assets/licenses/QAIRT-NOTICE.txt`). Distributed only as part of the app, not on their own; builds without them leave the Upscaling demo off |

See [LICENSE](LICENSE) for the repository summary and [app/licenses/index](app/licenses/index) for the complete per-file APK inventory (also browsable offline inside the app under **Settings → Licences**).

<details>
<summary>Network reproducibility &amp; AIMET licence provenance details</summary>

- **Reproducible builds (FSRCNNX & ArtCNN):** Both `.net` files rebuild from the unmodified upstream shaders in [demo/nets/src/](demo/nets/src/), our converter in [tools/nets/](tools/nets/), and our synthetic [calibration images](demo/nets/calibration/). They match byte-for-byte on the NumPy 2.5 wheels that created them; on other NumPy/BLAS builds every token and integer matches identically and float scales agree within `1e-5` (see [Additional tests](docs/BUILD.md#additional-tests)).
- **AIMET model zoo licence history:** Each zoo `.net` header records its upstream release and modifications (RGB folded to brightness, weights requantized to 8-bit). The original checkpoints were published in 2022–2023 under Qualcomm Innovation Center's revocable "Terms and Conditions of Use" (`LICENSE.pdf`). The upstream repository switched to BSD 3-Clause on 2026-02-12, and Qualcomm's model cards for these networks list BSD-3-Clause.
- **APK completeness check:** `app/build.ps1` generates `NOTICE.txt` and bundles licence texts from [app/licenses/index](app/licenses/index), failing the build if any APK entry is missing or modified.

</details>

**Additional permission under GNU GPL version 3 section 7.** If you modify the kit's GPL-3.0-or-later parts (the app, the demo helper, the self-test, the scripts, the tools, the tests and the CI workflow), or any covered work, by linking or combining them with Qualcomm's QNN runtime libraries of the Qualcomm AI Runtime SDK (QAIRT), or a modified version of those libraries, containing parts covered by the terms of Qualcomm's AI Stack License, the licensors of those parts grant you additional permission to convey the resulting work. The module (GPL-2.0) is not covered by this permission.
