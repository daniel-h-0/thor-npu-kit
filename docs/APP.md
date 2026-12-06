# The app (proposed 2026-12-05, not yet agreed)

The owner, 2026-12-05: the unlock should carry its own app, so that a Thor owner sees at a glance what is going on, confirms each step
as it comes, and can watch the LSFG test rather than only compare its checksum. Later, perhaps in a fork, the same app could become a
place for general NPU experiments outside DroidDeck. The scripts stay the core: the app runs the same packed files (same hashes) as
Thor settings' Run script as Root, so a report from the app and a report from the menu mean the same thing.

## How the app gets root

1. **Directly** (proven 2026-12-05 by `app/probe`, see FINDINGS): the app asks AYN's root service (PServerBinder) itself, as Thor
   settings does. The answer comes back as root, and a whole report comes back through a file the app created in its own folder,
   which root appends to. So every step runs from the app's buttons and the app sees each answer as it comes. With "Force SELinux"
   on, the lookup is refused; the unlock needs that switch off anyway, and the app says so when the lookup fails.
2. **Hand-off** (the fallback): the app puts the packed files into Download and sends the owner to Thor settings > Run script as Root
   with the file to pick named, then reads the report when it appears. The menu part is proven (2026-12-05). Reading back from
   Download is not proven: Android lets an app read a file there only if the app created it.

Every root command stays far below the service's 200-character limit and prints one line (the service reads one line). Longer work
goes into a script file that the app writes first, and one short command starts it.

## Screens (0.2)

**Both screens** (the default, when the app opens on the upper screen and a second screen exists): the upper screen shows the state
and the results, and the lower one shows the steps and the settings in two tabs. The lower screen is an Android `Presentation` window
owned by the app, as DroidDeck's lower screen is. Nothing tapped on the lower screen opens a dialog, because a dialog would land on the
upper one: confirmations open in place, and a report opens on the upper screen. **One screen** (switched off in Settings, opened on
the lower screen, or no second screen): the same parts in two tabs, NPU and Settings.

- **Header**: the app's name, one chip for the NPU (on, off, stopped, no root access), one line of facts (model, firmware, last
  restart), and a line for each thing that needs the owner (Force SELinux, a kernel the kit is not made for, a held lock).
- **Steps**: Check, Switch on, Self-test, each one row (name, state, button) with one line under it. The button opens the
  confirmation in place: what the step does and changes, its own yes, and Cancel. The switch-on's says that only the running system
  changes until the next restart, gives the worst case, and says it has been tried on one Thor. The step's lines show while it runs (on
  the upper screen too, with both screens), then its answer and a Report link. The self-test's row holds Lossless.dll (Choose, Change,
  Remove).
- **Frame generation**: the flip-book (Pause, Step, Hide NPU frame, speed; tap to zoom), labeled as a playback, not live, with the
  closeness to the true frame, repeatability and the time per frame at 120 Hz beside it.
- **Tensor unit**: the faulty lanes on a grid, with the exact width, the error rate at each width, and the note that frame
  generation does not use this unit.
- **Settings**: Use both screens (with why, when it is on but not in use), the scripts saved to Download for Thor settings' own
  menu, and About (version, commit, no permissions, the GitHub link, GPL-3.0-or-later, the engine's credit, the scripts' sha256).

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

1. The probe: done 2026-12-05 at 22:54Z. The direct path works, and nothing on the Thor was disturbed.
2. v1 as above, on the direct path: built 2026-12-05 (`app/`, version 0.1.0, see `app/README.md`). Offline checks: the report parser
   against the menu run's real reports, `go.sh` and `status.sh` in a Linux shell. First run on this Thor 2026-12-05 at 23:56Z, NPU
   already on: the owner ran the check and the self-test from the app; both exited 0 with the known answers (FINDINGS, "The app on this
   Thor"). The switch-on step was not run (nothing to switch on). The flip-book plays the
   self-test's three pictures back and forth; a played clip of many generated frames would need the self-test to save more pictures
   (a change to `selftest/frame.c` and a new `dist/thor-npu-test.sh`). The two-screen layout above (0.2.2) was checked on this Thor on
   2026-12-06 with both screens, with one screen and switched back (FINDINGS, "Both screens on this Thor").
3. A test on this Thor in its factory NPU state. That needs the owner's word again: one boot with the base image, as on 2026-12-05.
