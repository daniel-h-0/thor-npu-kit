<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Thor NPU Kit

The AYN Thor’s NPU can run **motion estimation for Lossless Scaling frame generation (LSFG)**. That frees GPU time for the game. Thor NPU Kit checks your handheld, enables the processor for the current boot and tests its accuracy and speed.

**Experimental · Snapdragon 8 Gen 2 models only · One rooted Thor tested · First release 0.8.1**

[Check compatibility](docs/VOLUNTEERS.md) · [Use the app](app/README.md) · [Build from source](docs/BUILD.md) · [How it works](docs/FINDINGS.md)

## Why use the NPU?

In [DroidDeck’s proposed LSFG integration](https://github.com/Droid-Deck/DroidDeck/pull/3674), moving motion estimation to the NPU saved **2.5 ms of GPU time per game frame at 2×** and **4.5 ms at 3×** in a Skyrim comparison in which neither path waited for the GPU before showing a frame ([#3688](https://github.com/Droid-Deck/DroidDeck/pull/3688)). The same branch displayed 120 frames per second in Skyrim’s menu at 2×, 3× and 4×. These measurements used a modified Thor and specific compositor settings. Frame generation can also increase latency.

![In a game, the GPU prepares the inputs, the NPU estimates motion, and the GPU draws the generated frame.](docs/motion.svg)

The kit enables and tests the processor. Games need a host app that integrates [lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon) or another compatible engine. Installing the kit alone leaves games unchanged.

## What the kit does

| Step | What you learn or change |
|---|---|
| **Check** | Reads the firmware, kernel, chip flags and processor state. Writes a compatibility report. |
| **Switch on** | Starts the compute DSP (cDSP), loading a kernel module if needed. The kit leaves boot partitions untouched. Restarting clears this runtime activation. |
| **Self-test** | Checks vector calculations and tensor operations separately. Add your own `Lossless.dll` to measure LSFG motion and compare a generated frame with a known reference. |

The [Android app](app/README.md) puts results on the upper screen and controls on the lower one. It also works on one screen. The same three packed scripts run through **Thor settings → Run script as Root**. The app also has two live demos on the NPU: frame generation with a performance readout, and neural upscaling from 540p.

## Before you run anything

- **Use only packed scripts.** The files under [scripts/](scripts/) are build inputs. Running them directly through the settings menu can execute individual lines as root. [Build only the check](docs/BUILD.md#standalone-check) with Python, or save them from a release's app (**Settings → Save to Download**).
- **Only on an AYN Thor.** Each script first reads AYN's maker and model properties ([identity.sh](scripts/identity.sh)). On any other device all three refuse before they write anything, and Check answers `not-thor` in one line. Off the Thor the app asks for no root access and keeps its steps and demos off; its This device tab still works.
- **The kit uses AYN’s built-in root service.** The goal is to work without installing root software. The one device tested was rooted, running firmware 1.0.0.377 with SELinux permissive. Enforcing mode (AYN's **Force SELinux** switch in Thor settings) blocks this method. Permissive mode reduces system protection.
- **Install only apps you trust.** The kit reaches the NPU through AYN's own root service, the one behind Thor settings → Run script as Root. Other apps use it too, [PULSE](https://github.com/keiretrogaming/pulse) among them. While Force SELinux is off, which the kit needs, any installed app can ask that service to run commands as root, with no permission of its own ([tested with a throwaway app](docs/LAB.md#an-installed-app-can-use-the-same-root-service-2026-12-05-2254z)). Turning Force SELinux on closes that path, as Android's own log shows, and stops the kit until it is off again.
- **Save your work first.** A refused processor start can restart the Thor. Three unexpected restarts occurred in earlier NPU experiments. Their cause is unknown. The module file, boot markers and reports can remain after a restart.
- **Expect differences between chips.** The tested unit reported a partially functional NPU. A passing check predicts compatibility. It cannot guarantee stability or correct arithmetic.

## Results on one Thor

| Workload | Measured result |
|---|---|
| Vector and fast-memory test | Reference checksums matched at all three requested power settings. |
| 1080p LSFG motion | 11.1 ms at 2×, 19.4 ms at 3× and 27.5 ms at 4× of NPU time per game frame, within the 16.7, 25 and 33.3 ms a game frame has at 120 Hz output. The timer excludes the final CPU blend. |
| Generated midpoint | 36.6 dB PSNR against the reference, compared with 19.9 dB for repeating the previous frame. Higher is better. |
| Tensor copy convolutions | Exact at 8 and 16 channels. Mismatches at 24 and 32. This LSFG engine uses the vector unit. |

[Full self-test report](app/test/fixtures/test-report-4.txt) · [Test coverage and limitations](docs/FINDINGS.md) · [Compatibility reports](docs/REPORTS.md)

Both paths completed all three steps from the original disabled NPU state: the settings menu on 2026-12-05, the app (0.3.2) on 2026-12-06. Check found the NPU switched off and fit to start, Switch on started it and the self-test passed.

## Releases

Releases are APKs on the [releases page](https://github.com/daniel-h-0/thor-npu-kit/releases), signed with the kit's release key; the first is 0.8.1. The key's certificate has the SHA-256

`18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23`

`apksigner verify --print-certs <APK>` prints it as `18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23`. An APK with any other certificate did not come from this project's releases. [Release key](docs/BUILD.md#release-key) explains how releases are signed.

## For contributors

Start with the [build and test guide](docs/BUILD.md). The [app design](docs/APP.md) covers status, reports and recovery. The [lab log](docs/LAB.md) preserves the original experiments. Contributions come under GPL-3.0-or-later with the section 7 permission below (changes to the module: GPL-2.0; to the documentation: CC BY-SA 4.0). A file added to the APK needs its part in [app/licenses/index](app/licenses/index).

The [module](module/) declares [GPL-2.0](LICENSES/GPL-2.0.txt). The [self-test](selftest/), the [demo helper](demo/), the [app](app/), the [scripts](scripts/), the [tools](tools/), the [tests](tests/), the CI workflow and the files at the top of the repository use [GPL-3.0-or-later](LICENSES/GPL-3.0.txt), as does the external LSFG engine. The [documentation](docs/) uses [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt). Their copyright holder is the Thor NPU Kit contributors, and [LICENSE](LICENSE) lists every part. The kit ships no Lossless Scaling DLL. No Qualcomm binary or SDK file is in this repository. An app built with `-Qairt` carries four object-code libraries of Qualcomm's QAIRT 2.52 runtime for the Upscaling demo, with Qualcomm's licence and notice files beside them in the APK. Qualcomm's AI Stack License allows distributing them as part of an application, not on their own; builds without them leave that demo off. [demo/nets](demo/nets/) carries ten upscaling networks converted to 8 bits: FSRCNNX 16-0-4-1 by igv ([LGPL-3.0-or-later](LICENSES/LGPL-3.0.txt)), ArtCNN C4F16 by Joao Chrisostomo and Kacper Michajłow ([MIT](LICENSES/ArtCNN-MIT.txt)), and from Qualcomm's AIMET model zoo SESR M5, M7 and M11 and QuickSRNet Small, Medium and Large, with guarded layouts of QuickSRNet Small and Medium (© 2022 Qualcomm Innovation Center, Inc., [BSD-3-Clause](LICENSES/aimet-model-zoo-BSD-3-Clause.txt)). The FSRCNNX and ArtCNN files rebuild byte for byte (with the numpy 2.5 wheels that made them; on other numpy builds every integer matches and the scales agree to 1e-5, see [Additional tests](docs/BUILD.md#additional-tests)) from their original shaders, kept as released in [demo/nets/src](demo/nets/src/), with the converter in [tools/nets](tools/nets/) and our own [calibration pictures](demo/nets/calibration/). Each zoo file's header names its release and how it was changed: its colour input and outputs folded to brightness, its weights requantised to 8 bits. Those checkpoints were published in 2022 and 2023 under Qualcomm Innovation Center's revocable "Terms and Conditions of Use" (the zoo's LICENSE.pdf then). The zoo's repository has been BSD 3-Clause since 2026-02-12, and Qualcomm's model cards for these networks name BSD-3-Clause. [app/licenses/index](app/licenses/index) lists every file of the APK with its licence, copyright holder, source and changes; the build makes the APK's NOTICE.txt and licence texts from it and fails if any file of the APK is not in it, and the app shows it offline under Settings → Licences. This project is independent of AYN, Qualcomm and Lossless Scaling.

**Additional permission under GNU GPL version 3 section 7.** If you modify the kit's GPL-3.0-or-later parts (the app, the demo helper, the self-test, the scripts, the tools, the tests and the CI workflow), or any covered work, by linking or combining them with Qualcomm's QNN runtime libraries of the Qualcomm AI Runtime SDK (QAIRT), or a modified version of those libraries, containing parts covered by the terms of Qualcomm's AI Stack License, the licensors of those parts grant you additional permission to convey the resulting work. The module (GPL-2.0) is not covered by this permission.
