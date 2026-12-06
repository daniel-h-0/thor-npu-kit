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

The build checks the [engine revision and DSP checksum](../tools/engine.ps1), rebuilds both modules, the native self-test and the live demos' helper, packs all three scripts, runs the Java report and PNG tests, and signs and verifies `app/out/thor-npu-0.4.0.apk`. See the console for the script and APK hashes. The first build generates a local development key in `app/.signing/`. Keep it private and retain it for upgrades. Different keys produce different APKs.

The engine checkout and [v0.1.0 DSP library](https://github.com/daniel-h-0/lsfg-hexagon/releases/tag/v0.1.0) live under `.deps/`. Preparation leaves existing files alone. If verification fails, inspect and move aside the mismatched input before rerunning it. Neither local builds nor [CI](../.github/workflows/build.yml) assume another workspace or a previous CI artifact.

### Individual components

```powershell
. ./tools/engine.ps1
Confirm-Engine
$ndk = Join-Path $env:ANDROID_HOME 'ndk/28.2.13676358'
./module/build.ps1 -Ndk $ndk
python module/pack.py
./selftest/build.ps1 -Ndk $ndk -Engine $Engine
python selftest/pack.py $Dsp
./demo/build.ps1 -Ndk $ndk -Engine $Engine
```

The module build uses NDK Clang and the Android 13 kernel interface described in [the module](../module/thor_npu.c). The native programs link the host code from the pinned engine. Its DSP counterpart is packaged separately. No build needs a copy of Lossless.dll.

The demos' helper (`demo/out/thor-npu-demo`) also has a root-shell check without the app: `thor-npu-demo serve-check <unused app uid> [network ...]`, run in a folder holding the helper, the engine's DSP library, the networks and (for frame generation) a `Lossless.dll`. It sends frames at the app's pace and prints the times and the pictures' scores. Its last line starts `SERVE-CHECK`. The simulator-generated reference data is tracked. Regenerating it with [make.py](../selftest/exact/make.py) needs the engine developer’s private simulator workspace.

## Additional tests

- **Shell and native results** — In Linux or WSL, run `bash tests/verdicts.sh` with a C compiler. Python discovery exercises packing, shell guards, report parsing and module layouts. The module tests skip until both modules exist. Shell tests need a POSIX shell, available through Git for Windows or Linux.
- **Kernel behavior** — In Linux or WSL with QEMU, dtc and a static AArch64 GCC toolchain, run `python3 tests/emulator/run.py /path/to/Image` after building both modules. Supply your own matching Thor kernel. The suite checks device creation and refusal cases on two virtual CPUs. It lacks the Qualcomm driver.
- **Demo networks** — With a C compiler (Linux or WSL), [test_demo.py](../tests/test_demo.py) also runs both networks through the helper's own reference arithmetic. Without one, that test skips.
- **QNN layout** — With Qualcomm’s SDK installed locally, follow [qnn_abi_check.c](../tests/qnn_abi_check.c) to compare offsets against your headers. This optional compile-time check cannot establish compatibility with every vendor library.
- **Root-service probe** — The separate [developer probe](../app/probe/README.md) is optional. It is never included in the main APK.

[Back to the kit](../README.md)
