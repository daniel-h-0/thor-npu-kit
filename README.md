<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Thor NPU Kit

**Unlock, verify, and benchmark the dormant Snapdragon 8 Gen 2 Hexagon NPU on AYN Thor and AYN Odin2 Portal at runtime—with no boot-partition flashing.**

> **Status:** Experimental · **Release `0.11.1`** · Supported: **AYN Thor** & **AYN Odin2 Portal** *(Snapdragon 8 Gen 2; not Thor Lite or other AYN models)* · **[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)**

[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/) · [Use the App](app/README.md) · [How It Works](docs/FINDINGS.md) · [Privacy](docs/PRIVACY.md) · [Build from Source](docs/BUILD.md) · [Releases](#releases)

> [!TIP]
> **Browse live community results:** See real-world compatibility, LSFG 1080p timings, HMX tensor lane behavior, and 10-model QNN upscaler benchmarks across AYN Thor and Odin2 Portal units on the **[Community Dataset Dashboard](https://daniel-h-0.github.io/thor-npu-data/)** ([CC0-1.0 data repository](https://github.com/daniel-h-0/thor-npu-data)). Submissions are strictly opt-in from the app's **Contribute** tab.

---

## Why unlock the NPU?

The Snapdragon 8 Gen 2 inside the AYN Thor and AYN Odin2 Portal carries a **Hexagon V73 NPU**, disabled at every boot because the chip flags that block as a "subset part" (`subset_parts=8000`). Enabling it lets host apps offload post-processing off the Adreno GPU:

![In a game, the GPU prepares frame inputs, the Hexagon NPU estimates motion, and the GPU blends and presents the generated frame.](docs/motion.svg)

- **GPU time saved in a game:** In [DroidDeck's NPU LSFG integration (#3674)](https://github.com/Droid-Deck/DroidDeck/pull/3674), offloading Lossless Scaling frame generation (LSFG) motion estimation to the NPU saved **2.5 ms/frame of GPU time at 2×** and **4.5 ms/frame at 3×** in a Skyrim comparison where neither path waited for the GPU before showing a frame ([#3688](https://github.com/Droid-Deck/DroidDeck/pull/3688)), displaying **120 fps** in Skyrim's menu at 2×, 3×, and 4×. *(Measured on 1 modified Thor with specific compositor settings; frame generation can add latency.)*
- **Neural upscaling too:** Quantized 8-bit super-resolution models (ArtCNN, FSRCNNX, SESR, QuickSRNet) run on the same NPU in **1.0–11.6 ms** at 540p→1080p (**1.7–5.2 ms** for ≤16-ch and guarded models). Exactness varies by chip—run in-app **Check QNN** to test your unit, or browse the [live community dataset](https://daniel-h-0.github.io/thor-npu-data/).
- **What this kit does (and doesn't do):** Thor NPU Kit **enables, verifies, and demos** the processor on your handheld. Games still need a host app integrating [lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon) or another compatible engine—installing this kit alone does not modify any games.

---

## Inside the Android app

The Android app supports both screens on Thor and a single-screen tab layout on either handheld. Version 0.11.1 can start the NPU sooner on Thor firmware 1.0.0.377 when [automatic activation](app/README.md#optional-startup) is enabled. It is off by default. Run Check and Switch on manually once before enabling it. Internet access is used only when you submit results.

![Thor NPU Kit across both AYN Thor screens: self-test results and 120 Hz timing bars on the upper screen, setup steps on the lower screen.](docs/images/app-dual-screen.png)

| Feature | What it does |
|---|---|
| **1 · Check** | Read-only scan of firmware, kernel symbol CRCs, chip flags, and cDSP state. Writes a compatibility report. |
| **2 · Switch on** | Starts the compute DSP (cDSP), loading a minimal runtime module (`thor_npu.ko`) if needed to enable it in RAM—boot partitions stay untouched. A restart clears the activation; the module file, boot markers and reports stay on disk. |
| **3 · Self-test** | Tests the HVX vector unit and HMX tensor unit independently. Add your own `Lossless.dll` to test 1080p LSFG motion accuracy and 120 Hz timing budgets. |
| **Live demos** | Real-time **Frame generation** (2×/3×/4× with a live NPU readout) and **Neural upscaling** (10 models, split view, 2× zoom, per-model status from your unit's **Check QNN**). |
| **This device** | Rootless chip & persisted FastRPC DSP query (any arm64 Android 12+ device) plus persisted in-app **Check QNN** verification on supported AYN handhelds. |
| **Contribute** | Strictly opt-in submission of an anonymized summary to the **[live CC0 dataset](https://daniel-h-0.github.io/thor-npu-data/)**, with a full JSON preview before sending. See [Privacy Policy](docs/PRIVACY.md). |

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
> - **AYN Thor & Odin2 Portal (Snapdragon 8 Gen 2) only:** Every script and the app gate strictly on `AYN` / `AYN Thor` and `AYN` / `Odin2 Portal` ([identity.sh](scripts/identity.sh)). On any other device (including Thor Lite, Odin2, and Odin2 Mini), the app asks for no root and keeps steps/demos disabled; scripts refuse immediately (`not-thor`) without writing anything.
> - **Chips vary—measure your own unit:** Community reports under the same `subset_parts=8000` flag show wide silicon variation. As of 2026-12-18, the HVX vector unit was exact on **46 of 64** AYN Thors (LSFG bit-identical on the 40 of them that finished with a DLL) and faulted on **18**; **12** of those 18 still produced timed frames of `32.0–36.8 dB`, though most lacked identical repeat checksums. HMX tensor units range from **exact through 32 ch (32/64; 10/10 QNN on 10 of 27 tested)** to **partial wide-layer faults** to **faults across all widths (0/10 QNN on 11 of 27)**. A passing **Check** predicts compatibility only; run **Self-test** and **Check QNN** to measure your chip, and compare on the [live community dataset](https://daniel-h-0.github.io/thor-npu-data/).

---

## Community results & measured performance

Live anonymized reports from handheld owners are published at **[daniel-h-0.github.io/thor-npu-data](https://daniel-h-0.github.io/thor-npu-data/)** ([CC0-1.0 data repository](https://github.com/daniel-h-0/thor-npu-data)). Snapshot across **64 distinct AYN Thors** (60 on `Thor_V1.0.0.377`, 3 on `.492`, 1 on `.293`; Android 13, SELinux permissive; 62 unlocked, 2 locked), all `QCS_KALAMAP-3-AC` with `subset_parts=8000`, as of 2026-12-18:

| Workload | Observed across reported units |
|---|---|
| **Runtime unlock (`Switch on`)** | Check was `eligible` on **59** Thors and already `running` on **5**. `switch_on` succeeded on **63/64** (62 loaded `thor_npu.ko`, 1 started without loading it); 1 report (`thor-0001`, already `running`) has no `switch_on` entry. |
| **Vector & VTCM exactness (HVX)** | **46/64 exact** across all 3 power levels (560M values). **18/64 faulted**: 17 got all 3 corners wrong and 1 (`thor-0008`) recorded no corner breakdown. |
| **1080p LSFG motion (NPU time/frame)** | **40/46** exact-HVX units passed (**36.6 dB** PSNR vs. **19.9 dB** repeat; `d4dfc9c6`, 25/25): **11.1–12.0 ms** (2× / 16.7 ms), **19.3–20.8 ms** (3× / 25.0 ms), **27.5–29.8 ms** (4× / 33.3 ms) *(excludes CPU blend)*. **12/18** vector-fault units produced timed frames of **32.0–36.8 dB** (**11.2–11.7 / 19.4–20.3 / 27.6–29.0 ms**), including `thor-0035` (`46c00fed`, 25/25, 36.6 dB) and `thor-0045` (`9935addf`, 1/25, 35.6 dB); the other 10 omitted repeat counts. 6 ran without `Lossless.dll`, 4 were incomplete, and 2 failed without timings. |
| **Tensor copy convolutions (HMX)** | **32/64 exact** at all widths (8–32 ch); **30/64 faulted** (24–32 ch on 11, 8–32 ch on 11, 16–32 ch on 6, 32 ch only on 1, 24 ch only on 1); **2/64 partial** (8 ch failed or crashed). *LSFG uses HVX vectors: 18 Thors with exact HVX had HMX faults and 5 with HVX faults had exact HMX.* |
| **In-app Check QNN (10 models)** | Across **27** Thors that ran it: **10/10 ok** on 10, **8/10** on 1, **7/10** on 2, **5/10** on 3, **0/10** on 11 *(a network passes when every layer is within one level of the reference, repeats match, and its picture is within 0.1 dB of reference: close, not bit-exact)*. |
| **AYN Odin2 Portal** *(added in `0.10.0`)* | **5 distinct units** in the dataset (4 on `Odin2Portal_V1.0.0.338`, 1 on `.457`; all `QCS_KALAMAP-3-AC`, `subset_parts=8000`, unlocked, SELinux permissive, `eligible` → `on`). All 5 faulted on HVX; 4 faulted on HMX (8–32 ch) and 1 was exact. 3 produced timed LSFG frames (`21.9`, `33.0` with `223c9203` 1/25, and `36.7 dB`; `11.1–11.3 / 19.3–19.8 / 27.4–28.2 ms`), 1 failed without timings (and scored **0/10** in Check QNN), and 1 skipped without `Lossless.dll`. *(Separately, an earlier community `v0.9.0` source build with the identity gate widened reported exact HVX, exact HMX, and `36.6 dB` / `d4dfc9c6` 25/25 LSFG.)* |

![Diagram of Hexagon V73 HVX vs. HMX units, illustrating an example unit with exact HVX frame generation and >16-channel HMX faults; other Thors test fully exact across all widths or fault on different lanes.](docs/npu-units.svg)

**[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** · [Full self-test fixture](app/test/fixtures/test-report-4.txt) · [Technical findings](docs/FINDINGS.md) · [Lab compatibility log](docs/REPORTS.md) · [Lab archive](docs/LAB.md)

---

## Releases

Download signed APKs from the **[GitHub Releases page](https://github.com/daniel-h-0/thor-npu-kit/releases)** (current version `0.11.1`, first public release `0.8.1`).

Every official release APK is signed with one release key. Verify any downloaded APK before installing:

```sh
apksigner verify --print-certs thor-npu-0.11.1.apk
```

Confirm the **sole** signer certificate SHA-256 matches:

- **Hex (`apksigner`):** `18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23`
- **Colon-separated (`keytool`):** `18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23`

An APK carrying any other certificate did not come from this project's releases. See [Release Key](docs/BUILD.md#release-key) for signing details.

---

## Contributing & documentation map

| Document / Resource | Audience |
|---|---|
| **[Live Community Dataset](https://daniel-h-0.github.io/thor-npu-data/)** ([repo](https://github.com/daniel-h-0/thor-npu-data)) | Everyone: live CC0-1.0 compatibility, LSFG, HMX lane heatmap, QNN benchmarks & per-unit explorer |
| [app/README.md](app/README.md) | End users: installing, dual-screen controls, demos, troubleshooting |
| [docs/VOLUNTEERS.md](docs/VOLUNTEERS.md) | Thor owners running the standalone read-only check |
| [docs/FINDINGS.md](docs/FINDINGS.md) | Technical overview: device tree, runtime module, HVX/HMX findings |
| [docs/APP.md](docs/APP.md) | App internals: integrity checks, IPC, `:probe` isolation |
| [docs/BUILD.md](docs/BUILD.md) | Building check scripts, APKs, `-Qairt` bundles, and running test suites |
| [docs/REPORTS.md](docs/REPORTS.md) & [docs/LAB.md](docs/LAB.md) | Initial lab bring-up compatibility table & original experiment archive |
| [docs/PRIVACY.md](docs/PRIVACY.md) & [intake/README.md](intake/README.md) | Anonymization rules, duplicate-prevention hash, CC0 dataset & Cloudflare Worker intake |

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
