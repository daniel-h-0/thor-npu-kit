<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Build and test

All builds run on the host. Nothing here installs software on the Thor. Run commands from the kit repository root.

## Standalone check

Use Python 3.10 or newer. No Android tools, engine, kernel or module build are needed.

```sh
python module/pack.py --check-only
```

The output is `dist/thor-npu-check.sh`. Record its full SHA-256 from the command output and verify the transferred file against it. The packed file contains one launcher line and the check body as comments. [Run the check](VOLUNTEERS.md).

## Development APK

The supported build host is Windows x64 with PowerShell 7, Git, Python, a JDK and Android SDK tools. Tested with Python 3.14. Use JDK 17 or newer on Windows (`JAVA_HOME`) or in WSL. A Windows SDK is required in either case. Set `ANDROID_HOME` if it lives outside the usual per-user directory.

Install SDK platform 35, build tools 35.0.0 and NDK 28.2.13676358, then run in PowerShell 7.

```powershell
# One network step. Fetch and verify the pinned engine and DSP library.
./tools/prepare_engine.ps1

# Offline from here. Pass -Python <path-to-python.exe> if needed.
./app/build.ps1
python -X utf8 -m unittest discover -s tests -v
```

The Upscaling demo runs on Qualcomm's QNN runtime, which is not in this repository. To build an app that carries it, give the folder of QAIRT 2.52.0.261104, Qualcomm's AI Runtime SDK, which you download from Qualcomm yourself under its licence (the kit neither fetches nor carries the SDK): `./app/build.ps1 -Qairt <SDK folder>`. The build checks four of its libraries byte for byte (`libQnnHtp.so`, `libQnnHtpPrepare.so`, `libQnnHtpV73Stub.so` and the unsigned `libQnnHtpV73Skel.so`), and puts them into the APK with the SDK's `LICENSE.pdf` and `QNN_NOTICE.txt` (as `assets/licenses/QAIRT-LICENSE.pdf` and `QAIRT-NOTICE.txt`, each checked against the sha256 in [app/licenses/index](../app/licenses/index)): the three ARM libraries as the app's native libraries (`lib/arm64-v8a`, extracted at install), the skel, which the DSP loads, as a file the app puts in its work folder. Without `-Qairt` (as in CI) the app builds the same way, and its Upscaling tab says that it carries no runtime.

The build checks the [engine revision and DSP checksum](../tools/engine.ps1), rebuilds both modules, the native self-test, the live demos' helper and This device's two libraries (`app/native/dspinfo.c` as `lib/arm64-v8a/libthornpu_probe.so`, and `app/native/qnncheck.c` with the helper's `demo/check.c` and `demo/net.c` as `lib/arm64-v8a/libthornpu_qnn.so`), packs all three scripts, writes the licence notices ([tools/licences.py](../tools/licences.py) from [app/licenses/index](../app/licenses/index): NOTICE.txt, the build's copy of the index and every licence text, into `assets/licenses`), runs the Java report, PNG, identity, DSP answer, QNN check and licence list tests, and signs and verifies `app/out/thor-npu-<version>.apk` (the manifest's versionName). It then checks the signed APK against the index and fails if any file of the APK is in no part of it, a part's file or licence text is missing or changed, or a name in the APK has a backslash ([tests/test_licences.py](../tests/test_licences.py) proves that check fails on each kind of gap, in CI). A new file in the APK needs its part in the index. See the console for the script and APK hashes. The first build generates a local development key in `app/.signing/`. Keep it private and retain it for upgrades. Different keys produce different APKs.

The engine checkout and [v0.1.0 DSP library](https://github.com/daniel-h-0/lsfg-hexagon/releases/tag/v0.1.0) live under `.deps/`. Preparation leaves existing files alone. If verification fails, inspect and move aside the mismatched input before rerunning it. Neither local builds nor [CI](../.github/workflows/build.yml) assume another workspace or a previous CI artifact.

### Release key

Released APKs are signed with one key that the maintainer keeps outside every repository. Its certificate's SHA-256 is

`18:C9:25:47:8D:05:8A:E1:BB:08:20:29:A7:94:83:65:36:2E:76:49:D5:1D:30:00:6E:31:81:90:F3:78:4B:23`

as keytool prints it. `apksigner verify --print-certs <APK>` prints it as `Signer #1 certificate SHA-256 digest: 18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23`, on the only such line. An APK with any other certificate is not a release of the kit.

To sign a build with the release key, give the build the key file where it is kept:

```powershell
./app/build.ps1 -Qairt <SDK folder> -Keystore <the key's .p12 file>
```

apksigner asks for the password in the console, so run the build in a console window with nothing piped or redirected. The build reads the key file where it is and never copies it. It refuses a key file inside a git work tree. It fails, deleting the APK, unless `apksigner verify --print-certs` shows exactly one certificate, the one above. Without `-Keystore` the build signs with the local development key as before. `-KeyAlias` names another alias; the default is `thornpukit`.

[tools/release-key.ps1](../tools/release-key.ps1) made the key, once:

```powershell
./tools/release-key.ps1 -Folder <a folder outside every repository> -DryRun   # checks, makes nothing
./tools/release-key.ps1 -Folder <the same folder>
```

keytool asks for the password itself: twice to make the key, once more to export the public certificate. The script never takes, stores or prints the password. It refuses a folder inside a git work tree, never replaces an existing key, and on Windows limits the key file to its owner, SYSTEM and Administrators. It writes `thornpukit.p12` (PKCS12, RSA 4096, valid 10,000 days; private) and `thornpukit.cert.pem` (public: its SHA-256 identifies signed APKs). Then:

1. Keep the password in a password manager.
2. Copy the `.p12` file to two places away from the build machine, for example an encrypted USB drive and an encrypted archive in storage you trust. Keep it out of every repository and every unencrypted cloud folder.
3. From each copy, run `keytool -list -keystore <copy> -storetype PKCS12`. It asks for the password and lists the key, which proves both. To prove the copy signs, build once with `-Keystore <copy>`: the build checks the certificate above. Delete that test APK afterwards; it is not a release.
4. Publish the certificate's SHA-256 with the releases. It is above and in the [README](../README.md#releases).

Without the key and its password, no update installs over an APK signed with it, and changing keys means uninstalling, which loses the app's data.

### Individual components

```powershell
. ./tools/engine.ps1; . ./tools/android.ps1
Confirm-Engine
$ndk = Join-Path (Resolve-AndroidSdk) 'ndk/28.2.13676358'   # (the SDK as app/build.ps1 finds it)
./module/build.ps1 -Ndk $ndk
python module/pack.py
./selftest/build.ps1 -Ndk $ndk -Engine $Engine
python selftest/pack.py $Dsp
./demo/build.ps1 -Ndk $ndk -Engine $Engine [-Qairt <SDK folder>]
```

The module build uses NDK Clang and the Android 13 kernel interface described in [the module](../module/thor_npu.c). The native programs link the host code from the pinned engine. Its DSP counterpart is packaged separately. No build needs a copy of Lossless.dll.

The demos' helper (`demo/out/thor-npu-demo`) also has two root-shell checks without the app. Run each in a folder holding the helper, the engine's DSP library, the networks, QNN's four runtime libraries (for upscaling) and a `Lossless.dll` (for frame generation), with `LD_LIBRARY_PATH` and `ADSP_LIBRARY_PATH` starting with that folder, as [demo.sh](../app/assets/demo.sh) sets them. `thor-npu-demo upscale-check <folder> <network file> [runs] [encoding] [answer file]` checks every layer of a network against the reference and times QNN's execute alone; with an answer file it also writes the answer and, beside it, the input. `thor-npu-demo serve-check <unused app uid> [network ...]` It sends frames at the app's pace and prints the times and the pictures' scores. Its last line starts `SERVE-CHECK`. The simulator-generated reference data is tracked. Regenerating it with [make.py](../selftest/exact/make.py) needs the engine developer’s private simulator workspace.

## Additional tests

- **Shell and native results** — In Linux or WSL, run `bash tests/verdicts.sh` with a C compiler. Python discovery exercises packing, shell guards, report parsing and module layouts. The module tests skip until both modules exist. Shell tests need a POSIX shell, available through Git for Windows or Linux.
- **Kernel behavior** — In Linux or WSL with QEMU, dtc and a static AArch64 GCC toolchain, run `python3 tests/emulator/run.py /path/to/Image` after building both modules. Supply your own matching Thor kernel. The suite checks device creation and refusal cases on two virtual CPUs. It lacks the Qualcomm driver.
- **Demo networks** — With a C compiler (Linux or WSL), [test_demo.py](../tests/test_demo.py) also runs every network through the helper's own reference arithmetic, with each of their two sets of numbers (540p and 720p). On Linux it also runs [net.c](../demo/net.c)'s kept networks through every path (missing, loaded, truncated, damaged, another QNN build, another network or encoding, refused by QNN, no System library, at most eight kept) on a stand-in for QNN ([fake_qnn.c](../tests/fake_qnn.c)), under the address and undefined-behaviour sanitizers. Without a compiler, those tests skip.
- **Network converter** — With numpy and Pillow, [test_nets_rebuild.py](../tests/test_nets_rebuild.py) rebuilds the shipped FSRCNNX and ArtCNN networks with [tools/nets](../tools/nets/) from their original shaders and the calibration pictures. With the numpy 2.5 wheels that made them (Windows and Linux) the result is byte for byte the shipped files; another numpy or BLAS sums in another order, so the test then requires every word and integer the same and each scale within 1e-5 of the shipped one (CI's Linux job, on Ubuntu's numpy 1.26: within 3.4e-7). Setting `KIT_REQUIRE_BYTES=1` requires byte for byte. The converter's own tests also run offline. Without numpy and Pillow those tests skip. Setting `KIT_REQUIRE_NUMPY=1` makes them fail instead, as CI's Linux job does.
- **QNN layout** — With Qualcomm’s SDK installed locally, `-Qairt` compiles [qnn_abi_check.c](../tests/qnn_abi_check.c) and [qnn_htp_check.c](../tests/qnn_htp_check.c) against its headers before the helper is built: the kit's own declarations of QNN's interface must have the SDK's layouts. This compile-time check covers the declarations, not the behaviour of a vendor library.
- **Root-service probe** — The separate [developer probe](../app/probe/README.md) is optional. It is never included in the main APK.

[Back to the kit](../README.md)
