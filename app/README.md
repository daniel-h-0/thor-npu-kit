# Thor NPU Kit (the app)

The kit's three scripts (check, switch on, self-test) from buttons. With both screens (the default), the upper screen shows the
state and the results, the lower one the steps and the settings; one screen holds both in two tabs. The app shows:

- the Thor's state at a glance;
- a confirmation in place before each step, saying what the step changes;
- the step's lines while it runs, and its answer;
- the self-test's pictures as a flip-book, with a close look at each;
- the tensor unit's faulty places drawn on a grid;
- settings: both screens or one, the scripts saved to Download, and About with the GitHub link.

Plan and reasons: `docs/APP.md`. Proven path: FINDINGS, "An installed app can use the same root service".

| | |
|---|---|
| Permissions | none (no internet, no storage) |
| Root | AYN's root service (PServerBinder), as Thor settings' Run script as Root; only commands under 200 characters, one line of output read |
| Files it runs | `dist/thor-npu-*.sh`, byte for byte, their sha256 built in and checked before every start; plus `assets/go.sh` (starts a step) and `assets/status.sh` (reads the state) |
| Where results go | the app's private folder (`files/run`): `<step>.log` (made by the app, root appends), the scripts' own reports and `thor-npu-test.png` |
| Lossless.dll | picked by the owner with the system file picker, copied into the app's folder, never bundled, removable |
| Package id, signing key | placeholders (`thornpu.app`, a throwaway key in `app/.signing/`, not tracked): the owner's choice before anything is shared |
| License | GPL-3.0-or-later |

```powershell
pwsh -File app/build.ps1     # offline: parser tests, then the APK in app/out/
```

The build needs the workspace's `scripts/android_build_toolchain.ps1` (the Android SDK and a JDK, WSL's here). A build outside the workspace,
for a fork, needs its own copy.

## What the screens read

- **The state** comes from `status.sh` (read-only, run when the app opens or comes back): the NPU's entry in the device tree, the NPU
  processor (remoteproc `32300000.*`), whether the unlock's module is loaded, SELinux, kernel, boot id and uptime.
- **A step** runs through `go.sh <step>`, which runs the packed file's script as one script (as the menu's launcher line does), with the
  file's path as `$0`. Its report lands beside it. A step outlives the app: leave it and come back, and the app picks the log up again. A
  step that was running when the Thor restarted shows as stopped by a restart. A step past its time limit shows as stopped too (check 2,
  switch-on 6, self-test 15 minutes). The switch-on and the self-test hold a lock while they run. The app reads it first and does not
  start a second run. A lock left by a killed run stays until the next restart.
- **Lossless.dll** is read only from the app's own folder: the self-test (version 3) no longer looks in Download when none lies beside it.
- **The flip-book** cuts the self-test's picture (three half-size pictures under a line of text; `selftest/frame.c`, `save()`) into the
  real frame, the NPU's frame and the next real frame. It plays them back and forth. Without the NPU's frame, each real frame is held twice
  as long. It is a playback of pictures made during the test, not a live view: the in-between picture is blended on the CPU.
- **The silicon grid** draws the lanes the self-test's report lists for its widest faulty run (layer, channel from 0, column and row of
  every 8x8 block).

## Not done yet

Start at boot, a live LSFG view (a GPU blend), and a bench for NPU experiments: later, perhaps in a fork. Run on this Thor so far: the
check and the self-test, with the NPU already on (2026-12-05); the two-screen layout, the one-screen layout and the switch between
them (0.2.2, 2026-12-06). The switch-on step from the app has not been run yet.
