<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Build and Test

All builds run locally on your host PC—nothing here connects to or modifies a Thor. Run commands from the repository root.

## Choose your build path

| Goal | Host requirements | Command | Output |
|---|---|---|---|
| **Check script only** | Python 3.10+ (any OS) | `python module/pack.py --check-only` | `dist/thor-npu-check.sh` |
| **Development APK (no QNN)** | Windows x64, PowerShell 7, Python 3.14, JDK 17+, Android SDK/NDK | `./tools/prepare_engine.ps1` then `./app/build.ps1` | `app/out/thor-npu-<ver>-noqnn.apk` (Upscaling demo disabled) |
| **Full APK (with QNN 2.52)** | Above + your own QAIRT `2.52.0.261104` download | `./app/build.ps1 -Qairt <SDK folder>` | `app/out/thor-npu-<ver>.apk` (all features enabled) |
| **Official release signing** | Above + maintainer's external `.p12` keystore | `./app/build.ps1 -Qairt <SDK> -Keystore <p12>` | Verified against published release certificate (defaults to live intake URL) |

---

## Standalone check

Requires only **Python 3.10+**—no Android SDK, NDK, or engine checkout needed:

```sh
python module/pack.py --check-only
```

Writes `dist/thor-npu-check.sh` (a single self-verifying launcher line with the check script packed as comments) and prints its SHA-256 checksum. Verify the file after transferring it to your Thor; see [Run the check](VOLUNTEERS.md).

## Development APK

### Host prerequisites

- **OS & Shell:** Windows x64 with **PowerShell 7**, **Git**, and **Python** (tested with Python 3.14)
- **JDK:** JDK 17+ on Windows (`JAVA_HOME`) or inside WSL
- **Android SDK (Windows):** Platform `android-35`, Build-Tools `35.0.0`, and NDK `28.2.13676358` *(set `ANDROID_HOME` if installed outside the standard per-user SDK path)*

### Build and test

```powershell
# 1. One-time network fetch: downloads and checksum-verifies the pinned lsfg-hexagon engine & DSP library into .deps/
./tools/prepare_engine.ps1

# 2. Fully offline from here (pass -Python <path> if python isn't on PATH)
./app/build.ps1
python -X utf8 -m unittest discover -s tests -v
```

### Bundling Qualcomm QNN (`-Qairt`)

No Qualcomm binaries live in this repository. To include the **Upscaling** demo and **Check QNN**, download **Qualcomm AI Runtime SDK (QAIRT) `2.52.0.261104`** yourself under Qualcomm's licence and pass its root directory:

```powershell
./app/build.ps1 -Qairt <QAIRT SDK folder>
```

`app/build.ps1` checksum-verifies four runtime files (`libQnnHtp.so`, `libQnnHtpPrepare.so`, `libQnnHtpV73Stub.so` into `lib/arm64-v8a/`; unsigned `libQnnHtpV73Skel.so` into `assets/`) along with `LICENSE.pdf` and `QNN_NOTICE.txt` (pinned in [app/licenses/index](../app/licenses/index); the APK carries them as `assets/licenses/QAIRT-LICENSE.pdf` and `QAIRT-NOTICE.txt`). Without `-Qairt` (as in [GitHub CI](../.github/workflows/build.yml)), the build still succeeds and the Upscaling tab explains that QNN is not bundled.

<details>
<summary>What <code>app/build.ps1</code> builds and checks under the hood</summary>

1. Verifies the pinned [lsfg-hexagon v0.1.0](https://github.com/daniel-h-0/lsfg-hexagon/releases/tag/v0.1.0) checkout and DSP checksum ([tools/engine.ps1](../tools/engine.ps1)) under `.deps/`.
2. Compiles both kernel modules, the native self-test, the demo helper (`thor-npu-demo`), and both unprivileged probe libraries (`libthornpu_probe.so`, `libthornpu_qnn.so`).
3. Packs all three root scripts and compiles/runs the Java unit tests (`BootPolicyTest`, `DeviceTest`, `DspInfoTest`, `LicencesTest`, `QnnCheckTest`, `ReportTest`, `SavedNameTest`, `SlotsTest`, `SubmissionTest`, `SubmitClientTest`).
4. Generates `assets/licenses/` (`NOTICE.txt`, index copy, licence texts) via [tools/licences.py](../tools/licences.py).
5. Signs `app/out/thor-npu-<version>.apk` (`thor-npu-<version>-noqnn.apk` without `-Qairt`; generating a private local dev key in `app/.signing/` on first run—keep it for local upgrades), audits every zip entry against [app/licenses/index](../app/licenses/index), and enforces that the only declared permissions are `INTERNET` and `RECEIVE_BOOT_COMPLETED`. `-IntakeUrl` defaults to the live production intake Worker (`https://thor-npu-intake.thornpukit.workers.dev`); pass `-IntakeUrl ''` to build an offline-only APK (keeping JSON preview, Copy JSON, and Share JSON active with network send disabled), or pass your own `https://` Worker URL.

</details>

---

## Release key

Official releases are signed with a single key stored outside every repository. Verify any downloaded APK against this SHA-256 fingerprint:

- **Colon-separated (`keytool`):** `18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23`
- **Hex (`apksigner verify --print-certs <APK>`):** `18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23` *(must be the sole signer line)*

An APK signed with any other certificate is not an official release of Thor NPU Kit.

### Signing a release build

Run interactively in a console window (unredirected, because `apksigner` prompts for the keystore password directly):

```powershell
./app/build.ps1 -Qairt <SDK folder> -Keystore <path/to/thornpukit.p12>
```

- The build reads the keystore in place (never copies it), refuses any keystore located inside a Git work tree, and automatically deletes the APK and aborts if `apksigner` reports anything other than the exact single certificate above.
- Pass `-KeyAlias <name>` to override the default alias `thornpukit`.

<details>
<summary>One-time release key creation &amp; backup checklist</summary>

[tools/release-key.ps1](../tools/release-key.ps1) generates `thornpukit.p12` (PKCS12, RSA-4096, 10,000-day validity; restricted ACL on Windows) and public `thornpukit.cert.pem` outside any Git repo:

```powershell
./tools/release-key.ps1 -Folder <external-folder> -DryRun   # dry-run validation
./tools/release-key.ps1 -Folder <external-folder>           # creates key; keytool prompts for password
```

1. Store the password in a password manager.
2. Back up `thornpukit.p12` to two encrypted off-machine locations (never in Git or unencrypted cloud sync).
3. Verify each backup with `keytool -list -keystore <copy> -storetype PKCS12` and a throwaway `-Keystore <copy>` build (deleting the test APK afterward).
4. Keep the certificate SHA-256 published here and in [README.md](../README.md#releases). Losing the key prevents in-place upgrades without uninstalling (which wipes app data).

</details>

---

## Individual components & CLI checks

<details>
<summary>Building kernel modules, self-test, and demo helper individually</summary>

```powershell
. ./tools/engine.ps1; . ./tools/android.ps1
Confirm-Engine
$ndk = Join-Path (Resolve-AndroidSdk) 'ndk/28.2.13676358'

./module/build.ps1 -Ndk $ndk
python module/pack.py
./selftest/build.ps1 -Ndk $ndk -Engine $Engine
python selftest/pack.py $Dsp
./demo/build.ps1 -Ndk $ndk -Engine $Engine [-Qairt <SDK folder>]
```

- `module/build.ps1` compiles `thor_npu.ko` with NDK Clang alone against the Android 13 ABI structs in [thor_npu.c](../module/thor_npu.c) (no kernel source tree required).
- No build step requires `Lossless.dll`. Simulator reference checksums in `selftest/exact/` are tracked; regenerating them with [make.py](../selftest/exact/make.py) requires the engine developer's simulator environment.
- **Standalone helper diagnostics** (run as root on-device with `LD_LIBRARY_PATH` and `ADSP_LIBRARY_PATH` prefixed to a folder holding `thor-npu-demo`, DSP skel, networks, QNN libraries, and optional `Lossless.dll`):
  - `thor-npu-demo upscale-check <folder> <net> [runs] [encoding] [answer]` — per-layer accuracy check + QNN execute timing.
  - `thor-npu-demo serve-check <uid> [net ...]` — paces synthetic frames over the demo loop and prints a `SERVE-CHECK` summary.

</details>

## Additional tests

| Suite | Environment | Command / Notes |
|---|---|---|
| **Shell & native verdicts** | Linux / WSL + C compiler | `bash tests/verdicts.sh` and `python3 -m unittest discover -s tests` (packing, guards, parsers, ELF layouts) |
| **QEMU kernel suite** | Linux / WSL + QEMU, `dtc`, static AArch64 GCC + matching Thor `Image` | `python3 tests/emulator/run.py /path/to/Image` — verifies device creation & refusal cases across 2 virtual CPUs |
| **Demo networks & cache** | Linux / WSL + C compiler | [test_demo.py](../tests/test_demo.py) runs reference arithmetic at 540p/720p and exercises `net.c` context caching against [fake_qnn.c](../tests/fake_qnn.c) under ASan/UBSan |
| **Network converter rebuild** | Python + `numpy` + `Pillow` | [test_nets_rebuild.py](../tests/test_nets_rebuild.py) rebuilds FSRCNNX & ArtCNN from [demo/nets/src/](../demo/nets/src/) and calibration frames. Exact bytes on NumPy 2.5 wheels (`KIT_REQUIRE_BYTES=1`), or identical tokens/integers with scales within `1e-5` on other builds (CI Linux: `≤3.4e-7`, `KIT_REQUIRE_NUMPY=1`) |
| **QNN ABI struct checks** | Local QAIRT SDK (`-Qairt`) | Compiles [qnn_abi_check.c](../tests/qnn_abi_check.c) and [qnn_htp_check.c](../tests/qnn_htp_check.c) against Qualcomm headers before building `thor-npu-demo`. This compile-time check covers the declarations, not the behaviour of a vendor library |
| **Root-service probe** | Optional standalone APK | Separate developer diagnostic in [app/probe/README.md](../app/probe/README.md) (never bundled in the main APK) |

[← Back to Thor NPU Kit](../README.md)
