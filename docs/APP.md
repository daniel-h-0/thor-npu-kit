# The app (proposed 2026-12-05, not yet agreed)

The owner, 2026-12-05: the unlock should carry its own app, so that a Thor owner sees at a glance what is going on, confirms each step
as it comes, and can watch the LSFG test rather than only compare its checksum. Later, perhaps in a fork, the same app could become a
place for general NPU experiments outside DroidDeck. The scripts stay the core: the app runs the same packed files (same hashes) as
Thor settings' Run script as Root, so a report from the app and a report from the menu mean the same thing.

## How the app gets root

1. **Directly**: the app asks AYN's root service (PServerBinder) itself, as Thor settings does. Whether an installed app may do that
   is not known. So far the service has been reached only from adb (through `app_process`) and from the settings app. `app/probe`
   answers that one question. If the answer is yes, every step runs from the app's buttons and the app sees each answer as it comes.
2. **Hand-off** (if not): the app puts the packed files into Download and sends the owner to Thor settings > Run script as Root with
   the file to pick named. It then reads the report when the report appears. The menu part is proven (2026-12-05). The reading back is
   not: Android lets an app read a file in Download only if the app created it, so the app would create the empty report first and
   the script would write into it. That needs a test.

Every root command stays far below the service's 200-character limit and prints one line (the service reads one line). Longer work
goes into a script file that the app writes first, and one short command starts it.

## Screens (v1)

- **Status**: model and firmware, SELinux, whether the boot chain switched the NPU off, the cDSP, the module, and the last self-test,
  each in plain words.
- **Steps**: Check, Switch on, Self-test. Each step says what it does and what it changes before the owner confirms. Switch-on loads a
  kernel module until the next restart, and nothing is written to the storage partitions. The script's lines show while it runs,
  then the answer.
- **LSFG test**: the owner picks `Lossless.dll` with the system file picker. The app never bundles it and copies it into its own
  folder. The view shows:
  - the still: frame A, the generated middle and frame B, with a magnifier and a difference view;
  - a played clip: the test scene at its own rate beside the same scene with generated frames between, looped. It is labeled as a
    recording made on this Thor's NPU just now: in v1 the in-between pictures are blended on the CPU, slower than real time, so the
    clip is not live.
- **Silicon**: the tensor unit's fault above 16 channels as a picture (the faulty places on a grid). Beside it, why frame generation
  still passes: its layers stay at 16 channels or fewer.
- **Reports**: the text reports, with a share button (Android's share sheet; the app has no internet permission).

## Properties

- No permissions: no internet, no storage. Plain Java, built with the Android SDK on the build PC: no Gradle, nothing downloaded.
  GPL-3.0, as the frame-generation engine.
- The root helpers ship inside the APK as the same files as `dist/`, with the same hashes.
- Nothing starts at boot in v1. A switch-on lasts until the next restart, as with the scripts.
- The package id and signing key are the owner's choice, made before anything is shared. The probe uses a throwaway of each.

## Later (perhaps in a fork)

Start at boot (opt-in); a live LSFG view (GPU blend, real time); a bench for NPU experiments (operation self-tests, timings, the
16-channel map, one's own models).

## Order

1. The probe (`app/probe`, built): install it, ask once from adb with the screen off (`am broadcast`), uninstall it. This needs the
   owner's word and a turn from the coordinating session. It needs no restart.
2. v1 as above, on the path the probe allows.
3. A test on this Thor in its factory NPU state. That needs the owner's word again: one boot with the base image, as on 2026-12-05.
