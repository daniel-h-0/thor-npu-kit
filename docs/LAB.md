<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Lab Log · December 4–8, 2026

> [!NOTE]
> **Historical experiment record (initial unlock through app 0.9.0).**
> Instructions, limits, and file names below reflect the builds tested on those dates. For current documentation, see [How It Works](FINDINGS.md), [App Architecture](APP.md), and the [Android App Guide](../app/README.md).

<details>
<summary>Jump to an experiment section</summary>

- [Why the NPU is off](#why-the-npu-is-off) &amp; [The routes](#the-routes)
- [How the runtime route works](#how-the-runtime-route-works)
- [The self-test](#the-self-test)
- [Thor settings' "Run script as Root"](#thor-settings-run-script-as-root)
- [An installed app can use the same root service (2026-12-05, 22:54Z)](#an-installed-app-can-use-the-same-root-service-2026-12-05-2254z)
- [The app on this Thor (2026-12-05, 23:56Z)](#the-app-on-this-thor-2026-12-05-2356z)
- [Both screens on this Thor (2026-12-06)](#both-screens-on-this-thor-2026-12-06)
- [The whole unlock from the app (2026-12-06)](#the-whole-unlock-from-the-app-2026-12-06)
- [The live demos on this Thor (2026-12-06 to 07)](#the-live-demos-on-this-thor-2026-12-06-to-07)
- [The identity gate on this Thor (2026-12-07)](#the-identity-gate-on-this-thor-2026-12-07)
- [This device and Check QNN on this Thor (2026-12-07)](#this-device-and-check-qnn-on-this-thor-2026-12-07)
- [The first release on this Thor (2026-12-08)](#the-first-release-on-this-thor-2026-12-08)
- [0.8.2 on this Thor (2026-12-08)](#082-on-this-thor-2026-12-08)
- [0.9.0 on this Thor (2026-12-08)](#090-on-this-thor-2026-12-08)
- [Test plan](#test-plan)

</details>

---

Baseline (2026-12-05): one rooted AYN Thor running firmware `Thor_V1.0.0.377_20260206`. It has its NPU on by another method. For the unlock's test its boot image was put back for one boot to the one from before that change, in which the boot chain switches the NPU off as on any Thor. Everything below about a *stock* Thor notes its exact source.

## Why the NPU is off

It is not AYN's doing. The chip (QCS8550, `QCS_KALAMAP-3-AC`) reports its NPU block as a "subset part": partly good (`/sys/devices/soc0/nsp` 0x1,
`subset_parts` 8000). Because of that flag, the boot chain writes `status = "no"` into the device tree's entry `/soc/remoteproc-cdsp@32300000` at every boot.
The kernel then never creates the device. Its driver, its signed firmware (`cdsp.mdt`), its memory and its power supplies are all on the device.

## What a stock Thor already offers

| Question | Answer | How sure |
|---|---|---|
| Root without rooting | AYN's `pservice` runs commands as root for any app that asks. "Run script as Root" in the settings uses it, and so does the app OdinTools | **Tested here:** a plain, non-root user got `uid=0(root)`, and the check, started as a whole file, ran that way from start to end. (From a command line it takes a small Java program through `app_process`: `service call` does not reach this service.) The settings menu itself does not start a file as one script: see below |
| Why that can load a kernel module | SELinux is permissive: AYN's "Force SELinux" switch is off by default. With it on, this would fail | Read here; that "off" is the default on a new Thor is an inference |
| Bootloader | Unlocked here. LineageOS's official Thor guide flashes without an unlock step | Likely for every Thor; only matters for the fallback |
| What the module calls | All four kernel functions are exported to modules, and their checksums were read from the vendor's own modules | Read here |

## The routes

| | Switch on at runtime (chosen) | Patch the boot partition (fallback) |
|---|---|---|
| What is changed | One word in the running kernel's memory | Four bytes in `vendor_boot` |
| Way back | Any restart | Writing the old image back. From a Thor that no longer boots: a PC and fastboot, **untested** |
| After a firmware update | Works as long as Android 13's module interface is the same | Gone, and has to be made again for the new image |
| Needed at every boot | Yes: run the script again, or a small app later | No |
| State | **Works on one Thor with its NPU switched off by the boot chain (2026-12-05): started from a PC through AYN's root service as whole files, and again directly from the Thor settings menu (Check, Switch on, and Self-test, below).** The packed builds also run when fed line by line as the menu does. Also in an emulator with the Thor's own kernel | Proven on one Thor since 2026-12-01 |

The Retroid Pocket 6 has a public unlock by the second kind of route ([rp6-npu-unlock](https://github.com/puzzled-pancake/rp6-npu-unlock)): a patched `dtbo` partition,
flashed from a PC. It shows that Qualcomm's signed NPU firmware starts on these chips.

## How the runtime route works

1. Manual activation waits until Android's start-up has given up on the NPU's loader (below) and at least two minutes have passed. The app's [experimental automatic timing](APP.md#startup-timing-in-the-development-build) has a separate guard.
2. `thor_npu.ko` looks up the entry and refuses unless it is exactly the expected one and says "no".
3. It points that word at "ok" and asks the kernel to create the device. Qualcomm's own driver takes it at once.
4. The script then starts the NPU's processor, with automatic recovery on.

**The known danger is a fault from step 3 on.** This kernel restarts the whole Thor when the NPU's firmware is refused. So before the module is loaded, the
script writes a note to storage and switches crash-dump mode off (in it, the Thor would wait for the power button). If the Thor comes back without anybody
having asked for a restart, the next run says so and stops, and only a second run goes on.

**The NPU's loader.** A stock Thor has a second Qualcomm driver, the cDSP loader, whose only job is to start the NPU when "1" is written to its switch
`/sys/kernel/boot_cdsp/boot`. Android's start-up writes that once (`init.qti.kernel.rc`, `on early-boot`) through a helper that waits for the switch to appear.
On a stock boot the loader waits for an NPU that never comes, so the switch never appears, and the helper gives up after about a minute (61 s on the Thor
tested, then init ends it). The module makes the NPU appear, the loader then attaches at once and its switch appears. After that minute nothing writes to it
and it starts nothing (seen on the Thor). Inside that minute the helper's write would start the NPU a second time, before recovery is on: so the script waits.

## Not known

- How other units behave. The fault in the NPU may be different on each. The self-test (below) tells an owner.
- A whole game session with the NPU switched on this way. The self-test's frame generation and FastRPC ran; a game did not.
- What caused the three restarts of 2026-12-01 and 2026-12-02.
- The Thor Lite. It has another chip, and nothing here is made for it.

## The self-test

Run on one Thor on 2026-12-04, with the NPU switched on by its boot image. Three parts, each in a process of its own:

| Part | What is compared | Result there |
|---|---|---|
| Vector unit and fast memory | The whole frame generation engine on made-up weights and computed pictures, against the answers of its code in Qualcomm's simulator (`selftest/exact`) | Exact: 560 million values at three speeds |
| Frame generation | With `Lossless.dll`: the frame between two known ones, against the true one; the time for 2x, 3x and 4x to 120 fps; 25 repeats | 36.6 dB (19.9 dB for the old frame again), 11 ms, 20 ms and 28 ms, always the same answer |
| Tensor unit | Convolutions that only copy bytes, so that one answer is right. 8, 16, 24 and 32 channels | Exact up to 16. Above that about 1 value in 13,000 is wrong, in 3 or 6 fixed places, always by the same two bits |

The last line is the fault that was known from this Thor, found again by an independent program, and by two versions of Qualcomm's software. So the test finds real faults.

Started from a PC by a plain user through AYN's root service, as a whole file, on 2026-12-04: the same answers with nothing else on the NPU, with another program holding
the NPU open (an idle frame generation service, which went on undisturbed), and without any `Lossless.dll`. A second start while the first run is at work does nothing.
That service reads one line of a script's output and then closes the pipe, and the next line printed ends the script. The first version of the test died of it with an empty report.
So the scripts run apart from what started them and write to their report only (since 2026-12-05 the packed file's launcher line does that; see below).

What the tensor test had to learn about the Thor's own system, which is where it gets Qualcomm's software (QNN) from:

- It is version 2.0.1 of July 2022. Its function table is shorter than later ones (`selftest/qnn_abi.h`).
- It does not know the Thor's chip number (603) and stops. The test process gets a private view in which the number is 519, the phone version of the same chip. Nothing outside it sees that.
- It cannot build a convolution that also carries the optional parameters `dilation` and `group`.

## Thor settings' "Run script as Root"

Running check 2 from the menu on 2026-12-05 left an empty report and nothing else. What the menu does was then read from AYN's
settings app (OdinSettings 2.0 of 2026-02-05, `RunScriptActivity`) and seen on the Thor:

- **It does not run the picked file.** It reads the file line by line and hands each line to AYN's root service on its own, one after the other. The
  service runs each line through `sh -c` from `/`, with `$0` "sh", and waits for it (a `sleep 3` line took 3.2 s) before the next one goes. Nothing one
  line defines exists on the next, and no line is told where the file is. So no script written as an ordinary script can work from the menu.
- **Only short lines run.** The service ran a command of 212 characters whole and did nothing with one of 262 or more: nothing ran, and nothing came
  back. A command of 4,000 characters crashed the service, and Android started it again at once. Nothing that long was sent again.
- **The firmware itself changes `/data/adb`.** AYN's runtime library (`/system/lib64/libandroid_runtime.so`, firmware 1.0.0.377) has a loader
  for a module of its own in Google's DroidGuard process (`com.google.android.gms.unstable`, which runs Play Integrity checks). When Android starts
  that process, the loader has the root service, through its socket `/dev/rsinput`, run `chmod -R 666 /data/adb/`. It then tries to load
  `/data/adb/arm64-v8a.so` into the process, and has the root service run `chmod -R 660 /data/adb/` after it (one of its two code paths leaves out
  that second step). The strings are in the library (`zygisk_file_permissions`, `zygisk_module_entry`, the two commands, the file's path), and it was
  seen at work on 2026-12-05 at 07:16:15Z, in the same millisecond as the process started (the strings checked twice). That file is not on the Thor looked at. On a rooted Thor this does harm: Magisk keeps its modules in `/data/adb`, and with
  those modes they do not start at the next boot. It came three times that day. The first came 14 seconds after the long command above had crashed
  the root service, most likely a Play Integrity check at the same moment. The scripts here have nothing to do with it. What it does on a Thor
  without root is not known.
- **The service makes its files readable by root alone.** The scripts make their reports ordinary files of their folder (mode 664, the folder's owner),
  so the Files app can open them. Each report is made anew and written only through the file it opened (`scripts/fresh.sh`): a link left at its
  name is removed, never written through.

So the scripts are packed (`tools/menu_safe.py`). Every line of a packed file is a comment except one, of 188 characters, and no line is longer than 190.
That line reads the `#: ` lines out of each `.sh` file in `/data/media/0/Download`, the Download folder of the Thor's first user, and runs them as one
script only if their sha256 begins with the 24 hex digits the line itself carries. It hashes the very text it then runs, read once, so what runs is
exactly the script of that build, whatever else lies in the folder, and a file that is incomplete or changed runs nothing. The script runs in a session of
its own with no input or output, with the file as `$0`. Started as a whole file (`sh file`) from the Download folder, the same line does the same. So for
the menu the file has to be in the Download folder itself, with a name ending in `.sh`. Every other line of a packed file, run alone, does nothing, and
a file planted beside it with the same launcher but a script of its own does not run (both tried on the PC: `tests/test_menu_safe.py`).
(The first packed builds found the file by a marker line that the file declared about itself; an automated review pointed out that a file planted in the
Download folder could carry the same marker. On a Thor any app can already get root from AYN's root service, so that added little, but the launcher
now checks what it runs.)

Earlier builds, line by line: only check 2 was ever started from the menu. Of the switch-on script, `mkdir /dev/thor-npu-on` and the write that
switches crash-dump mode off would each have run alone, and of the self-test, `mkdir /dev/thor-npu-test`. Nothing else in either would have done anything
on its own.

**Stand-in, 2026-12-05, with the NPU on.** The three packed builds were fed to the root service from a PC one line at a time, in order, through the same
call the settings app makes (about 0.13 s a line; the menu takes 13 ms):

- check 3 (95 lines): its whole report was in the Download folder, as an ordinary file of that folder, before its last line had been sent (12 s);
- the switch-on script (197 lines): "ON: the NPU was on already", nothing changed;
- the self-test (1,988 lines) ran whole, with `Lossless.dll` from the Download folder. It gave the same answers as before: picture checksum
  `d4dfc9c6`, 36.6 dB, the vector unit exact, the tensor unit wrong in the same six places (8761 of 113.2 million values at 32 channels), and 11.2, 19.5 and
  27.8 ms for 2x, 3x and 4x. Its copy had been meant to be refused, with one character of its payload changed, but that character was in the archive's
  time field, which unpacking ignores. The frame generation service that held the NPU went on undisturbed.

The root service was not restarted and ran no `chmod` during those 2,280 calls. Those were the first packed builds. The builds whose launcher checks the
hash of what it runs were fed the same way the same morning: check 3 again wrote its whole report before its last line had been sent, while a planted
file beside it, found first and carrying the check's own launcher and hash line with a script of its own, did not run; the switch-on script, with one
character in the middle of its module changed, again only said "ON: the NPU was on already". That build of the self-test was fed later the same day
with one character changed in the middle of its compressed payload (line 829 of 1,988; on a PC its contents then unpacked with the wrong checksum,
while the unchanged build's matched): the launcher started it (beside the check in the same folder), and before the 250th line had been sent the script
had answered "not tested: this file is incomplete, download it again". Its program did not run, no picture was made, its folder and its lock were gone
afterwards, the root service was not restarted, and the audit of `/data/adb` afterwards found nothing to repair.

**The menu itself, 2026-12-05 at 20:22Z.** Check 3 (that hash-checking build, placed in Download) was launched interactively via Thor settings → Run
script as Root and confirmed. Its whole report was in the Download folder at 20:22:58Z, an ordinary file of that folder (mode 664, the folder's owner),
saying it was started as root in the root service's own context. It answered "this Thor's NPU is switched on already", which was right: that Thor's
own boot had started it. The check left nothing behind (no folder under `/dev`, no process), the root service was not restarted (it had run since the
boot), and the audit of `/data/adb` afterwards found nothing to repair.

**The whole unlock from the menu, with the NPU switched off, 2026-12-05 at 22:04Z.** The Thor was booted once with its boot image from before its own NPU change:
its NPU entry is the factory one, the boot chain wrote "no" into it, and nothing started the NPU. Three minutes into that boot, with a kernel
log recorder running, the three packed files were launched interactively in Thor settings → Run script as Root, one after the other, each in the Download folder:

- the check (22:04:22Z): "this Thor has a switched-off NPU, and the unlock is made for exactly this" (the unlock's module fits this kernel: yes);
- the switch-on script (22:04:38Z): "ON: the NPU is on until the next restart". The kernel created `32300000.remoteproc-cdsp`, Qualcomm's driver loaded
  the signed firmware, FastRPC opened its channel to the NPU, and the loader attached late and started nothing; `thor_npu` was loaded, nothing else;
- the self-test (22:05:13Z), with `Lossless.dll` from the Download folder: the vector unit exact at all three speeds, 11.5, 19.9 and 28.2 ms
  for 2x, 3x and 4x to 120 fps, 36.6 dB, the same picture checksum `d4dfc9c6` as every run before, and the tensor unit wrong in the same six places
  (8781 of 113.2 million values at 32 channels).

No restart, and nothing in the kernel's log beyond what a normal NPU start prints. Each report was an ordinary file of the Download folder when its
script was done. Then the cDSP was stopped and the NPU image put back with the one-shot boot guard, with a second restart (both restarts after the audit
of `/data/adb`, which found nothing to repair).

UI note: the settings menu opens a window that shows each line as it sends it (mostly the long `#BIN` payload lines scrolling past) and
closes automatically after the last line without showing the script's verdict. Because the answer only appears in the report file under Download, the user docs call out where to look.

## An installed app can use the same root service (2026-12-05, 22:54Z)

The question for the app (`docs/APP.md`): can an ordinary installed app reach the service behind the menu? The throwaway probe (`app/probe`: no
permissions, signed with a throwaway key) was installed with `adb install`, invoked once with the screen off (`am broadcast`), and uninstalled.

- **Control first**, through the proven adb path (`app_process`, adb's shell user): `uid=0(root) ... context=u:r:pservice:s0 Permissive`.
- **The app** (uid 10141, `untrusted_app`): the service lookup through `ServiceManager` worked (hidden API not refused at target SDK 33).
  The one-line reply came back from the call itself: `ANSWERED: uid=0(root) gid=0(root) groups=0(root) context=u:r:pservice:s0 Permissive`.
- **A whole report comes back**: the app created an empty file in its own folder, root appended three lines into it (`id`, `getenforce`,
  `uname -r`), and the app read all three back. That is how the app's steps will return their reports; no storage permission is needed.
- **SELinux**: the log shows `avc: denied { find } ... name=PServerBinder scontext=u:r:untrusted_app ... tcontext=u:object_r:default_android_service
  ... permissive=1`. With "Force SELinux" on, the app would be refused at the lookup. The unlock needs that switch off anyway (its scripts stop if
  it is on), so the app adds no condition. The app must say so plainly when the lookup fails.
- **Nothing disturbed**: pservice kept its pid (1456 before and after), the probe is gone (`pm path` empty), the temporary files are removed,
  the launcher was in front with no game before and after, and no adb socket was left.

So the app can run every step itself and show each answer as it comes. The hand-off to the settings menu stays as the fallback, and the scripts
stay usable on their own.

**Self-test 3 (2026-12-05, from the app's code review).** The self-test used to fall back to `Lossless.dll` in the Download folder when none
lay beside it. Run from the app's own folder, that would hand a file any app may put into Download to a program running as root. The
self-test now reads `Lossless.dll` only from beside itself. From the menu that is the Download folder, so nothing changes there. Its program
and library inside are the same bytes as before (the packed payload is identical); only that line and the version in its first line
changed. It first ran on a Thor from the app (next section).

## The app on this Thor (2026-12-05, 23:56Z)

The app (version 0.1.0, placeholder id `thornpu.app`, throwaway key) was installed with `adb install` and opened on-device. Afterwards the app's folder was read
as root from the PC (read-only). The Thor had its NPU switched on already (renamed image, cDSP running), with the resident
frame-generation service running and no game.

- **The state card**: `status.sh` ran as `uid=0`, `u:r:pservice:s0`, SELinux Permissive. The status read was whole (`end=1`).
- **The check** (23:56Z): it exited 0 and answered "this Thor's NPU is switched on already". The report lies beside the script in the app's folder.
- **Lossless.dll**: selected with Android's system file picker and copied by the app into its own folder (7,521,280 bytes, readable
  only by the app).
- **The self-test** (23:58Z, self-test 3): it exited 0. Frame generation WORKS: 11.1, 19.2 and 27.3 ms for 2x, 3x and 4x to 120 fps; 36.6 dB;
  the picture checksum `d4dfc9c6`, the same as every run before. The tensor unit is wrong in the same six places (8847 of 113.2 million values at
  32 channels). The picture `thor-npu-test.png` lies in the app's folder. No lock was left behind.
- **Beside the resident service**: the self-test ran while the frame-generation service held its own session on the NPU. That service was idle,
  because no game was running. The service kept running through it, with the same pid and 1 h 52 min elapsed afterwards. So an owner who
  already has a service on the NPU need not stop it for the self-test, at least while no game runs.
- **Nothing disturbed**: pservice kept its pid (1456 at the install and afterwards), so the `/data/adb` audit was not needed. No adb socket was left.

Visual check: the silicon grid rendered properly, but the flip-book did not appear. The self-test's picture was in the app's folder (912,229
bytes, readable by the app). It ends with an IEND chunk whose checksum is `00 00 00 00` instead of `ae 42 60 82`, read from the file on the
Thor. `frame.c` computed each chunk's checksum as `crc32(crc32(0, type), data, n)`, and zlib's `crc32()` returns 0 when it is handed no data,
which is the case for IEND. Desktop viewers ignore that, but Android's decoder can refuse the file. The log held no decoder line to prove it.
App 0.1.1 (installed 01:19Z) puts only IEND's fixed checksum right before decoding, and says why when a picture still cannot be shown.
`frame.c` is fixed for the next self-test build; test 3's packed file still writes the zero.

## Both screens on this Thor (2026-12-06)

App 0.2.0 (both screens, a Settings tab) was installed at 01:57Z and opened on-device. Passive captures of both panels (screenshots over adb,
with no input) showed two layout faults, and a read-only `dumpsys activity top` showed their cause in
the view tree:

- The header row's spacer, a plain `View` asked to wrap its content, took all the height it was offered (988 px). That left the results,
  which were drawn, in an area of zero height. So the upper screen showed only the header, halfway down.
- The tab labels kept a column's default width (match the parent). The first tab filled the row and squeezed the second into a column
  one letter wide, and that column's height left a gap above the steps.

0.2.1 (03:07Z) fixed both. The captures then showed every layout as intended:
- With both screens, the results are on the upper screen, and the steps and settings are on the lower one.
- Switched off in Settings, everything is on the upper screen in two tabs, and the lower screen goes back to the launcher.
- Switched on again, both screens are used, and the chosen tab is kept.

0.2.2 (05:34Z) shows the tensor fault in amber beside the green pass, says what the grid's grey blocks are, and makes the switch's track
visible when it is off. pservice kept its pid (1456) through both installs.

## The whole unlock from the app (2026-12-06)

A review pass made 0.3.0: one shared preflight for the check and the switch-on, check 4 with a `RESULT` line (`eligible`, `offline`, `running`,
`blocked` or `unknown`), Switch on only after a check-4 `eligible` or `offline` from the same boot, and test 4, which checks the whole payload's
sha256 before unpacking. Version 4 of the self-test sets its exit code from frame generation alone; the tensor unit's fault is reported but never
fails it.

- **0.3.1, NPU on already.** Check 4 answered `running`. Self-test 4 passed: picture checksum `d4dfc9c6` as in every run before, 11.1, 19.4 and
  27.5 ms for 2x, 3x and 4x, the tensor unit wrong in the same six places. Both reports are fixtures of the parser's tests.
- **0.3.2, from the factory NPU state.** The Thor was booted once with the `base` image (factory NPU entry, boot chain wrote "no"). The
  app's buttons were tapped over adb on the lower screen: Check (`eligible`, also a fixture),
  Switch on ("ON" at 09:29:42Z, no restart) and Self-test 4 (frame generation WORKS, exit 0, checksum `d4dfc9c6`).
- **What the run showed.** The self-test's confirmation opened below the lower screen's edge, out of sight, and the switch-on's answer kept the
  script's `ON:` prefix. 0.3.3 scrolls the confirmation into view and drops the prefix; both were seen fixed on that boot.
- **Seen once.** Right after 0.3.3 was installed over the open app, Android reported that the launcher was not responding (input to one of
  its activities timed out) every few seconds until the next restart. The launcher's process was paused at the time, as a service on that Thor
  pauses it while it is hidden. An install over the open app earlier that morning left no such report, so the cause is not proven.

The Thor's own boot image was put back with a restart afterwards, and the audit of `/data/adb` found nothing to repair.

## The live demos on this Thor (2026-12-06 to 07)

**Measured on one Thor (2026-12-06), helper and engine from a root shell with a C client** (`thor-npu-demo serve-check`, [selfcheck.c](../demo/selfcheck.c); the upscaler's answers and times also with `thor-npu-demo upscale-check` beside the self-test of the DroidDeck work's upscaler (the reference upscaler below), 23:58Z, the Thor cool and nothing else on the NPU; the helper as built at commit 61e7b6e). The client sends frames as the app does: one every multiplier's worth of 120 Hz refreshes, none while the last frame on its bank has no answer, for 3 seconds at each multiplier. An answer is due when the first frame generated from it is: multiplier + 1 refreshes after its frame.

| What | Result |
|---|---|
| Frame generation, 1080p, full flow | NPU 11.3 ms a game frame at 2× (16.7 ms budget), 19.8 ms at 3× (25), 27.7 ms at 4× (33.3) |
| The helper at the app's pace | Keeps up at all three: no frame dropped, no answer late. Its own time a frame 12.2, 21.0 and 29.2 ms. An answer 12.3, 20.9 and 28.9 ms after its frame on average (longest 14.9, 24.0 and 31.9), due after 25, 33.3 and 41.7 ms |
| Before that | The first versions took 19.8 to 40.3 ms a frame, longer than a game frame, and would have fallen behind. Their CPU work ran on whatever core they landed on. The helper now runs on the faster cores with a clock floor, and uses NEON for the halving and the conversion (checked byte for byte against the plain code at every start). Making the six levels and copying them to the engine went from 4.6 to 0.33 ms |
| Generated frames, the generate step on the CPU from the helper's motion | 33.8 to 34.9 dB against the scene drawn at each timestamp, at every k/m of 2×, 3× and 4×; showing the frame before again: 18.1 to 23.0 dB |
| Upscaling on QAIRT 2.52 as the app carries it, beside the reference upscaler on the same 540p picture | The same answer byte for byte, both networks, in both orders (4 of 4) |
| QNN's execute alone for one 540p picture, mean of 49 after the first | FSRCNNX 16-0-4-1 2.25 ms, ArtCNN C4F16 1.68 ms. The reference upscaler's own self-test, which times the same call, in the same minutes: 2.30 and 1.73 ms (mean of 50 with the first; about 2.30 and 1.72 without it). The helper's whole run with its two copies: 2.40 and 1.83 ms |
| The networks on the NPU against their own reference | Every layer within one level; 41.40 and 45.43 dB against the 1080p truth (the reference 41.39 and 45.38; bilinear 39.95) |
| The helper through its socket, upscale only (`serve-check`) | Both networks ready in 0.8 s; 2.25 and 1.70 ms a picture |
| The Thor's own QNN 2.0 (v2.0.1, 2022), which the upscaler does not use (the self-test's tensor test still does) | Refuses the networks' own numbers (error 1000 at the first convolution). With the bias given one scale it takes them but computes the first convolution up to 38 levels off. With one scale a layer (requantized) it runs them at 38.8 and 43.9 dB, in 7.3 and 3.9 ms |

**Kept networks and the 720p set, in an ordinary app (2026-12-07 04:34Z).** A separate test app ran net.c as of commit d08aaa3, with every QNN library from the app's own folder. It ran as an ordinary app (untrusted_app) under permissive SELinux. Run 20261207T043454Z made 153 checks and none failed.
- **First start:** one process prepared and kept both networks at 960×540 and 1280×720 (missing, saved 1).
- **Second start:** a second process loaded the four kept files, with the same SHA-256, in 7 to 9 ms. `libQnnHtpPrepare.so` was never loaded, by net_loaded and by the process's maps. The first process, the control, did load it.
- **Answers:** kept answers were byte for byte the freshly prepared ones at both sizes. The 540p ones matched the test bed and the root helper. The 720p ones matched the reference upscaler's, the 720p set's first run on the NPU.
- **Times:** QNN's execute on a kept network took 1.684 / 2.680 ms for ArtCNN C4F16 and 2.255 / 4.234 ms for FSRCNNX 16-0-4-1, at 540p / 720p. That is within 0.2 % of a freshly prepared one.

**The demos in the app (0.4.0 as built at d08aaa3, 2026-12-07 09:08-09:24Z).** The app was installed over 0.3.3 on the same Thor and both tabs were run from the upper screen, each for about 20 s, the screen on. The resident LSFG service of another app (another app's NPU frame generation) stayed running throughout. It had no client during the run (its engine closed, its power vote dropped).
- **The start:** each Start had demo.sh start the helper through AYN's root service with the runtime libraries copied from the APK. The helper pinned itself to cores 3-7 with its clock floor, checked its NEON paths, and ended with exit 0 at each Stop. Its private folder was removed. The root service and the other service kept their processes.

| What | Result |
|---|---|
| Frame generation, 1080p, full flow, 120.0 Hz, each multiplier from its own start | Keeps up at all three: every refresh shown (120 a second; 60, 80 and 91 of them generated at 2×, 3× and 4×), no game frame shown again, none not sent, no late refresh |
| NPU per game frame | 11.21 ms at 2× (longest 11.49, 16.7 ms budget), 19.50 at 3× (19.82, 25), 27.72 at 4× (29.52, 33.3). The helper's own time a frame 12.20, 20.73 and 29.22 ms |
| An answer after its frame | 12.5, 21.1 and 29.5 ms on average (longest 13.0, 21.9 and 31.6), due after 25, 33.3 and 41.7 ms. The root-shell figures above: 12.3, 20.9 and 28.9 |
| Upscaling, QNN's execute for one 540p picture | ArtCNN C4F16 1.90 ms (longest 1.97), FSRCNNX 16-0-4-1 2.47 to 2.48 ms (longest 2.57). That is 10 to 13 % above the root-shell figures (1.68 and 2.25), with the app drawing and reading back on the GPU at the same time (7.3 to 7.6 ms a picture) |
| The helper's whole upscale run, and the pace | 2.60 and 3.10 to 3.21 ms a picture with its copies; 59 pictures a second. The networks were prepared in 831 and 754 ms |
| Brightness against the scene drawn at 1080p (the scene moves, so each second differs) | ArtCNN 43.98 dB, bilinear 40.37. FSRCNNX 41.56 against 40.54 in one second, 42.27 against 43.36 in another |

One fault, in the readout only: after a change of multiplier while running, the NPU lines said "Waiting for the NPU's first motion" while generated frames kept coming (80 a second at 3×, none shown again). The renderer numbers its jobs from 0 again at each change and kept the last number it had read. 0.4.1 resets it.

**0.4.1's readout fix (as built at 829f8ba, 2026-12-07 09:41-09:44Z).** It was installed over 0.4.0 on the same Thor, and the installed APK read back with the built APK's hash. In one frame generation run, started at 3× and switched to 4× after about 40 s, the first look after the switch (16 s later) showed the 4× NPU lines, where 0.4.0 would still have said "Waiting". At 3×: 120 a second shown, 80 of them generated, none shown again, none not sent, none late; NPU 19.42 ms a game frame (longest 19.74), an answer after 21.0 ms. At 4×: 120 shown, 90 generated, 0, 0 and 0; NPU 27.69 ms (longest 28.12), an answer after 29.5 ms. The other service again had no client.

Not yet tried on hardware:
- **Kept networks under enforcing SELinux.** The run above was permissive only. The Kit's own helper keeps nothing.
- **The helper beside the other service while that service serves a game.** In the run above it had no client.

## The identity gate on this Thor (2026-12-07)

**0.4.2's identity gate on the Thor (as built at 730af59, 2026-12-07 11:18-11:29Z).** It was installed over 0.4.1 and the installed APK read back with the built APK's hash; the scripts the app ran had the built hashes. On a Thor the gate let everything through as before. Check 4 read "AYN Thor (AYN)" and answered running ("this Thor's NPU is on already"). Self-test 4, run with no other NPU client, answered as before: the vector unit exact at all three speeds; frame generation 11.2, 19.5 and 27.7 ms a frame at 2×, 3× and 4× (longest 11.5, 20.2 and 28.2), 36.6 dB, the same 25 times out of 25; the tensor unit exact at 8 and 16 channels with its known fault from 24 channels. Off the Thor the gate is tested only offline (`DeviceTest`, `test_app_gate`).

## This device and Check QNN on this Thor (2026-12-07)

**Ask the DSP before the tab (2026-12-03).** A separate test app on this Thor asked indexes 0 to 10 from an ordinary app's process and got every answer, with SELinux enforcing as well as permissive. The device nodes were hidden from it under enforcing (EACCES). A root probe there saw index 11 refused (rc 14).

**0.5.0's tab on the Thor (as built at fd2c5e0, 2026-12-07 11:32-11:35Z).** It was installed over 0.4.2 and the installed APK read back with the built APK's hash. The NPU was on, another NPU client sat idle beside it, and SELinux was permissive. The facts read AYN AYN Thor, QTI QCS8550, kalama and qcom, Android 13 (API 33), soc0 QCS_KALAMAP id 603 revision 2.0, `/dev/fastrpc-cdsp` not there and `/dev/adsprpc-smd` there, and `libcdsprpc.so` listed by the vendor. One tap of Ask the DSP answered within seconds: Hexagon V73 (0x1008c73), code from apps yes, 4 vector contexts of 128 bytes, 8 MiB × 1 of VTCM, matrix unit 0 and 0 as reported, asynchronous FastRPC and status notification yes, domain support 0, 0.65 ms an answer on average, and QNN in this app V73. Indexes 11 and 14 were refused with rc 14. Index 11's refusal took 525 µs, like the DSP's answers (321 to 1703 µs); it is index 11's first from an app's process. Index 14's took 24 µs, as quick as `DOMAIN_SUPPORT` (32 µs), which the library answers itself, so the library may have refused index 14 without asking the DSP. The `:probe` process was gone when looked for afterwards. The probe's own lines are kept as [fixtures/dspinfo-thor.txt](../app/test/fixtures/dspinfo-thor.txt), and `DspInfoTest`'s Thor case is these lines. Not yet tried: Share, the tab under enforcing SELinux, 0.5.1's refusal on another AYN device, and any other device. The app installs on arm64 devices with Android 12 or later only (its native libraries are arm64, its minimum API 31).

**0.6.0 on the Thor (as built at e28da28, 2026-12-07 12:27-12:35Z).** It was installed over 0.5.0 and the installed APK read back with the built APK's hash. Its native library folder held the APK's five libraries byte for byte, its work folder the APK's files byte for byte, and the three QNN libraries 0.5.0 had copied there were gone. The NPU was on, another NPU client sat idle beside it (no client of its own), and SELinux was permissive.
- **Demos.** The helper mapped QNN's three ARM libraries only from its private copy, and those matched the APK. Upscaling: FSRCNNX 2.48 ms a picture, ArtCNN 1.90 ms (0.4.0: 2.47 and 1.90). Frame generation in one run, the multiplier changed while running: every refresh shown at 2×, 3× and 4×, none repeated, none late, NPU 11.23, 19.54 and 27.65 ms a game frame (0.4.0: 11.21, 19.50, 27.72). Both helpers ended with exit 0.
- **Check QNN.** It read 2 of 2 ok. Every layer of both networks was within one level of the reference. QNN 2.52 came from the app's own `lib/arm64`, and its performance vote was in place. QNN's execute took 1.76 ms (ArtCNN) and 2.30 ms (FSRCNNX).
- **The same answers as root.** The root helper's own `upscale-check` of each network, run from a private copy the way demo.sh makes one, gave the same answer and the same input, byte for byte. Its execute took 1.68 and 2.25 ms, so the app's was about 5 % slower. The cause is not established: neither check pins cores (only the demos' `serve` does), and a separate test app's load test ran 1.68 and 2.25 ms as an ordinary app. The app's prepares were slower too, 1.6 to 2.2 s with every result read back and 4.1 to 4.6 s as the demo runs it, against root's 0.4 to 0.5 s and 0.7 to 0.8 s; both ran in fresh processes. Each figure is from one run.

**0.7.0 on the Thor (as built at 794a826, 2026-12-07 23:36Z to 2026-12-08 00:31Z).** It was installed over 0.6.0 and the installed APK read back with the built APK's hash; its native library folder held the APK's five libraries byte for byte. The NPU was on and another app's resident LSFG service stayed running beside it.
- **The scripts since 0.6.1.** `fresh()` passed 6 of 6 under the system shell (mksh), as the shell user and as root. Check, run from the app, wrote its report as designed: a plain file, mode 664, owned like its run folder.
- **Upscaling, ten networks at 540p.** QNN's execute for one picture: ArtCNN C4F16 1.90 ms, FSRCNNX 16-0-4-1 2.47, SESR M5 2.40, M7 2.87, M11 4.73, QuickSRNet S 1.13, M 1.78, S guarded 2.84, M guarded 5.33. Each ran at 58 to 59 pictures a second, a rate the read-back sets (7.2 to 7.8 ms a picture). QuickSRNet L could not be chosen: the network row did not wrap and squeezed its pill to nothing (0.7.1 wraps the rows). The note about wide layers was seen under QuickSRNet M and under none of the networks of 16 channels or fewer.
- **Check QNN.** It read 7 of 10 ok. The networks this unit computes exactly, those of 16 channels or fewer and the two guarded layouts, matched every time with every layer within one level: ArtCNN 1.73 ms, FSRCNNX 2.31, SESR M5 2.24, M7 2.76, M11 4.53, QuickSRNet S guarded 2.71, M guarded 5.18. The raw QuickSRNet S, M and L gave answers that differed between repeats (largest layer differences 21, 34 and 22 levels): this unit's fault on layers wider than 16 channels. L took 11.56 ms. The root helper's answers for ArtCNN, SESR M7 and QuickSRNet S guarded equalled the app's byte for byte.
- **Frame generation: a fault in 0.7.0.** At 1080p, full flow, on the 120 Hz screen: at 2×, 120 shown a second, 55 of them generated, 4 game frames shown again, 2 late refreshes, NPU 11.23 ms a game frame; at 3×, 121, 75, 5 and 3, 18.87 ms; at 4×, 120, 71, 15 and 17, 23.67 ms. Shown plus late makes 122, 124 and 137 refreshes a second, more than the screen has. 0.7.0 took each draw's slot from the vsync time read at the draw before. A draw that found the time not yet renewed counted one refresh, and the next draw counted the same gap again. The game then ran ahead of the screen and its answers fell due sooner than the screen allowed; 0.6.0 kept up at all three multipliers, with nothing shown again and nothing late. 0.7.1 counts from the last new time instead (`Slots`, checked by `SlotsTest`).
- **Closing.** Stopping the app ends its process but leaves its task in the recent apps. Android can bring a task left there back to the front: 0.6.0's did, twice, hours after its run. The run therefore also removed the app's own task, and the launcher stayed on both screens. The warmest readings: CPU 53.4 °C, GPU 48.3, NPU 49.1, after the Upscaling demo.

**0.7.2 on the Thor (as built at 0fc5b50, 2026-12-08 02:16Z to 02:34Z).** It was installed over 0.7.0 and the installed APK read back with the built APK's hash; its native library folder held the APK's five libraries byte for byte. The NPU was on and the other app's resident LSFG service ran beside it throughout, untouched.
- **Frame generation, the fault fixed.** At 1080p, full flow, on the 120.00 Hz screen, SurfaceFlinger's own present times for the app's surface showed 120 frames presented and no refresh missed in every whole second, at all three multipliers. The app read: at 2×, 120 shown a second (121 in one reading, the next 120), 60 of them generated, NPU 11.24 to 11.29 ms a game frame; at 3×, 120, 80, 19.63 ms; at 4×, 120, 90, 27.70 ms, with an answer after 29.4 ms on average where 41.7 ms were allowed. No game frame was shown again, none went unsent and no refresh was late. The NPU times are within 0.5 % of 0.6.0's 11.23, 19.54 and 27.65 ms.
- **The rows wrap.** QuickSRNet L can be chosen, and it answers: ready in 564 ms, 11.70 ms a picture on the NPU, 39 pictures a second, 46.11 dB against bilinear doubling's 44.40. The note about wide layers shows under the raw QuickSRNet S and M (32 channels) and L (64), and under neither guarded layout. The Frame generation tab's rows wrap whole.
- **Save to Download.** Download held an earlier copy that Android had stored as "thor-npu-check.sh (1)". After Save to Download it held the three scripts under their own names only, each byte for byte the APK's, all three this app's in the media store, and the app said "Saved: 3 scripts in Download." Those names are the ones the settings menu's launcher looks for (`Download/*.sh`); the menu itself was not opened in this run.
- **Closing.** Stopping the app ended its processes; its task stayed in the recent apps and was removed, as with 0.7.0. The system log had no crash or fatal line from the run. The warmest readings: CPU 53.8 °C, GPU 47.1, NPU 49.5, after the Upscaling demo.

**0.8.0 on the Thor (as built at 718f5af, 2026-12-08 04:37Z to 05:09Z).** The first build under the new package id `io.github.daniel_h_0.thornpukit`, signed with the release key. Android installs a new id beside the old one, not over it, so 0.7.2 (`thornpu.app`) was uninstalled first and 0.8.0 installed fresh. The installed APK read back with the built APK's hash and carried the release key's certificate (SHA-256 `18c925478d05…4b23`); its native library folder held the APK's five libraries byte for byte. The NPU was on and the other app's resident LSFG service ran beside it throughout, untouched.
- **What the switch keeps.** Before the uninstall, the three scripts in Download were checked against the new APK's and were the same byte for byte, so the settings menu finds the same scripts either way. After it they were untouched, and the media store listed them with no owning app. Uninstalling removes the app's private folder and the copied `Lossless.dll` with it. Here it was held aside as root and put back into the new app's run folder with that folder's owner, mode 600 and SELinux context, and the app read "Lossless.dll chosen (7.2 MB)". Without root the DLL is chosen again in the app.
- **Check.** It answered "this Thor's NPU is on already" and wrote its report as designed: a plain file, mode 664, owned like its run folder.
- **Check QNN.** It read 7 of 10 ok, as 0.7.0 did. Exact every time, with every layer within one level: ArtCNN 1.70 ms, FSRCNNX 2.29, SESR M5 2.25, M7 2.69, M11 4.54, QuickSRNet S guarded 2.67, M guarded 5.21. The raw QuickSRNet S, M and L differed between repeats (largest layer differences 22, 34 and 28 levels; L took 11.61 ms): this unit's fault on layers wider than 16 channels.
- **Frame generation at 2×.** At 1080p, full flow, SurfaceFlinger's present times for the app's surface showed 120 frames presented and no refresh missed in each of 8 whole seconds (1,029 presents over 8.57 s, 120.00 Hz). The app read 121 shown a second, 60 of them generated, NPU 11.25 ms a game frame (longest 11.47), as 0.7.2's 11.24 to 11.29 ms. No game frame was shown again, none went unsent and no refresh was late.
- **Closing.** Stopping the app ended its processes and closing removed its task. The system log had no crash or fatal line from the run; the one line flagged was the probe process ending itself after Check QNN, as designed. The readings at the end: CPU 48.3 °C, GPU 42.0, NPU 42.8.
- **Not the Kit: a half-dismissed lock screen.** The test script woke the Thor and dismissed its lock screen 0.8 s later. The system UI then stayed in its lock-screen state while the window manager reported none, and it took every touch on both screens. Sleeping, waking and dismissing again, 3 s apart, cleared it. A script that wakes the Thor should let the lock screen finish drawing before it dismisses it.

## The first release on this Thor (2026-12-08)

**0.8.1 on the Thor (as built at aa5e740, versionCode 25, 2026-12-08 07:31Z to 07:46Z).** 0.8.1 is 0.8.0's app under its own version. The release APK (`thor-npu-0.8.1.apk`, SHA-256 `7a18a776a9f7…8754`) was installed over 0.8.0 as an update: the same id and the same release key, so the app's data and its copied `Lossless.dll` stayed. The installed APK read back with the release APK's hash and carried exactly the release key's certificate (SHA-256 `18c925478d05…4b23`); its native library folder held the APK's five libraries byte for byte and nothing else. The copied DLL kept its hash, uid, mode 600 and SELinux context. Before the install, the three scripts in Download were byte for byte the release APK's. The NPU was on and the other app's resident LSFG service ran beside it throughout, untouched.
- **Open.** A cold start on the upper screen. Settings → About read "Thor NPU Kit 0.8.1" and "Built from aa5e7402ca91".
- **Check.** It answered "this Thor's NPU is on already" and wrote a fresh report as designed: a plain file, mode 664, owned like its run folder.
- **Check QNN.** It read 7 of 10 ok, as 0.7.0 and 0.8.0 did. Exact, with every layer within one level: ArtCNN 1.73 ms, FSRCNNX 2.32, SESR M5 2.24, M7 2.69, M11 4.71, QuickSRNet S guarded 2.67, M guarded 5.22. The raw QuickSRNet S, M and L failed (largest layer differences 18, 34 and 25 levels; L took 11.59 ms): this unit's fault on layers wider than 16 channels.
- **Frame generation at 2×.** At 1080p, SurfaceFlinger's present times for the app's surface showed 996 presents over 8.29 s at 120.00 Hz and no refresh missed. Each whole second counted 120 presented, except one that counted 119 with none missed (a second's boundary falling between two presents). The app read 120 shown a second, 60 of them generated, NPU 11.25 ms a game frame (longest 11.66), as 0.8.0's 11.25 ms. No game frame was shown again, none went unsent and no refresh was late.
- **Closing.** Stopping the app ended its process and closing removed its task. The system log had no crash or fatal line from the run. The readings at the end: CPU 47.3 °C, GPU 40.8, NPU 41.6.

## 0.8.2 on this Thor (2026-12-08)

**0.8.2 on the Thor (as built at 91ae677, versionCode 27, 2026-12-08 11:12Z to 11:36Z).** The release APK (`thor-npu-0.8.2.apk`, SHA-256 `6837fa7ee06c…1812f`) was installed over 0.8.1 (`vc25`) as an in-place update: the same package id (`io.github.daniel_h_0.thornpukit`) and release key (`18c925478d05…4b23`), keeping the app's private data and copied `Lossless.dll`. The installed `base.apk` read back with the release APK's hash and carried solely the release key's certificate; its native library folder held the APK's five libraries byte for byte and nothing else. The copied DLL kept its hash (`626b196d7996…f0eb`), uid, mode 600 and SELinux context. The NPU was on and the other app's resident LSFG service ran beside it throughout, untouched.
- **Open & pre-measurement upscaling.** Cold start in 182 ms on the upper screen. Settings → About read "Thor NPU Kit 0.8.2" and "Built from 91ae67786988". Before Check QNN had run, the Upscaling tab showed neutral layout facts only ("Widest layer: 16 channels. Not yet verified on this device: run Check QNN under This device to test accuracy.") with no single-unit assumptions.
- **Ask the DSP & Check QNN (persisted).** Ask the DSP answered Hexagon V73 (`0x1008c73`), unsigned PD yes, 4 × 128-byte HVX contexts, 8 MiB × 1 VTCM. Check QNN answered `QNN-CHECK 7 of 10 ok` (`7 of 10 ok (3 wrong)` chip, Share button present) and persisted `files/run/qnn-check.txt` (`65,547 B`, mode 600): exact (every layer within one level, identical across repeats) on ArtCNN C4F16 (1.72 ms), FSRCNNX 16-0-4-1 (2.31 ms), SESR M5 (2.24 ms), M7 (2.71 ms), M11 (4.54 ms), QuickSRNet S guarded (2.68 ms), and M guarded (5.21 ms); failed (differed between repeats) on raw QuickSRNet S (1.04 ms, diff 18), M (1.62 ms, diff 34), and L (11.61 ms, diff 22). Upscaling updated live to amber on raw QuickSRNet S (`largest layer diff 18; outputs differed between repeats`) and green on QuickSRNet S guarded (`Verified exact on this device (2.68 ms QNN execute). Masked layout (slots 7, 15, 23 and 31 idle).`).
- **Save to Download (identical-bytes detection).** Before the run, `Download/` held three unowned scripts from an earlier install (`owner_package_name=NULL`): `thor-npu-check.sh` matched 0.8.2 byte for byte, while `thor-npu-on.sh` and `thor-npu-test.sh` differed. Tapping Save to Download reported `Saved: 0 scripts in Download; 1 already up to date. Not saved: thor-npu-on.sh, thor-npu-test.sh...` and left `Download/` untouched with no duplicate `(1)` files created.
- **Layout toggle & cold-restart survival.** Toggling **Use both screens** off and back on preserved both Ask the DSP (`Hexagon V73`) and Check QNN (`7 of 10 ok (3 wrong)`) results in memory. Stopping the app, removing its task, and cold-starting it again (295 ms) reloaded the persisted QNN check automatically on both **This device** (`Measured on this device`) and **Upscaling** (`Verified exact on this device (2.31 ms QNN execute)`).
- **Check & Self-test (post-0.6.1 script + tensor repeat check).** Check wrote a fresh report (mode 664, owned like its run folder): `RESULT: running`, `this Thor's NPU is on already`. Self-test ran end-to-end (`Works`): vector unit exact across all three speeds (560M values); frame generation 36.6 dB (vs. 19.9 dB repeat), 25 of 25 runs identical (`d4dfc9c6`), 11.2 / 19.4 / 27.6 ms (longest 11.5 / 20.1 / 28.8 ms) at 2× / 3× / 4×. The new repeat-determinism check in `tensor_unit.c` verified that even in QNN 2.0.1 copy convolutions, while 8 and 16 channels are exact and errors stay confined to the same 3 of 4,608 places at 24 channels (1 in 19,507) and 6 of 6,144 places at 32 channels (1 in 12,892, bits 5 and 6 both cleared when only one is set), **20 of 27 outputs differed between repeat runs** at both 24 and 32 channels. The Tensor unit card rendered this directly: `Exact at 8 and 16 ch; faults at 24 and 32 ch. At 32 ch: 1 in 12,892 wrong across 6 of 6,144 positions (varied between repeats).`
- **Frame generation at 2×.** At 1080p, SurfaceFlinger's present times showed 1,013 presents over 8.43 s at 120.00 Hz with 120 presented and 0 refreshes missed in every whole second (8 of 8). The app read 120 shown a second, 60 generated, 0 shown again, 0 not sent, 0 late; NPU 11.15 ms a game frame (longest 11.54), engine 7.89 ms, answer after 12.4 ms on average.
- **Closing.** Stopping the app ended its process and closing removed its task. Logcat since pre (9,606 lines) held 0 crash or fatal lines. Readings at end: CPU 56.4 °C, GPU 44.4, NPU 44.7.

## 0.9.0 on this Thor (2026-12-08)

**0.9.0 on the Thor (as built at 2e6c27b, versionCode 29, 2026-12-08 23:35Z to 23:41Z).** The release APK (`thor-npu-0.9.0.apk`, SHA-256 `cce9f365d1d1…c8721`, `45,681,696 B`) was installed over 0.8.2 (`vc27`) as an in-place update (`versionCode 29` because `28` was reserved by the local `0.8.1` way-back APK): same package id (`io.github.daniel_h_0.thornpukit`) and release key (`18c925478d05…4b23`), requesting strictly `android.permission.INTERNET` only. The installed `base.apk` read back with the release APK's exact hash and sole release certificate; all five native libraries matched the APK byte for byte with no extras; `Lossless.dll` (`626b196d7996…f0eb`, mode 600, uid 10188, identical SELinux context) and persisted `qnn-check.txt` (`b6d30bce…12e8`, `65,547 B`) survived untouched. The NPU was on and the resident LSFG service ran beside it throughout, untouched.
- **Dual-screen Contribute UI & exact JSON preview.** Cold start in 437 ms on the upper screen with **Steps** / **Settings** on the lower screen. The new **Contribute** tab displayed `Ready`, automatically picking up persisted Step 1 Check, Step 3 Self-test (HVX, LSFG 1080p timings & checksum, coarse HMX summary without die coordinates), and Check QNN (`7/10 exact, 10 upscalers`), while marking **Ask the DSP** optional. The consent checkbox defaulted unchecked with **Submit anonymously** disabled. The exact on-device JSON preview (`9,070 B`, `meta.kit_commit: "2e6c27b535ea"`, `0x5d` section mask, zero file paths or install tokens) passed both `tools/validate_report.py` and `intake/src/validate.js` with zero errors.
- **Live `201 Created` submission.** Checking consent and tapping **Submit anonymously** solved the live Proof-of-Work challenge and posted over HTTPS to `thor-npu-intake.thornpukit.workers.dev`, returning `Submitted anonymously. Your summary is queued for validation before joining the public CC0 dataset.`, disabling the button as **Already submitted**, and recording `sub_mask=93` (`0x5d`) in `shared_prefs/settings.xml`.
- **Ask the DSP persistence & live `200 Updated` upsert.** Running **Ask the DSP** on **This device** persisted `files/run/dsp-info.txt` (Hexagon `V73` / `0x1008c73`, unsigned PD 1, `4 × 128B` HVX, `8 MiB × 1` VTCM). Returning to **Contribute** populated the `dsp` JSON block, automatically reset the consent checkbox to unchecked, and flipped the button to **Update submission**. Re-consenting and submitting returned `Submission updated. Your new benchmark results replaced this device's earlier entry for this firmware.`, restored **Already submitted** (disabled), and updated `sub_mask=125` (`0x7d`).
- **Cold-restart survival & clean close.** Stopping the app and cold-starting it again (412 ms) reloaded both persisted `dsp-info.txt` (`Included`) and **Already submitted**. Logcat since pre (12,626 lines) held 0 crash or fatal lines. Stopping the app ended its process, removed its recents task, and left Cocoon on both panels.
- **Quarantine PR sync & live dashboard.** Running `sync.yml` on `daniel-h-0/thor-npu-data` (run `48189102402`) exported exactly 1 sanitized record (`thor-0001`, confirming the `200 Updated` upsert replaced the row in place with all six sections and 0 privacy leaks) into PR #1. Merging PR #1 deployed `thor-0001` live to `https://daniel-h-0.github.io/thor-npu-data/` (`Deploy GitHub Pages` run `48189521650`).

## Test plan

1. **Emulator: done, 2026-12-04, 12 of 12 as wanted.** `tests/emulator/run.py` starts the Thor's own kernel in QEMU with the same switched-off entry. The module loads, changes the entry and the
   kernel creates the device. A second load, another chip, another status and a missing entry are refused with nothing changed. The check module changes nothing. Tried on two emulated processors,
   one of them with pointer signing, branch protection and memory tags.
2. **One Thor, check module only: done, 2026-12-04.** `thor_npu_check.ko`, loaded once through AYN's root service while the NPU was in use. The Thor's kernel (firmware 1.0.0.377) accepted the
   module and ran it, so its form, its checksums and its control-flow check are right there too. It answered "this device has no /soc/remoteproc-cdsp@32300000: nothing done" and was not kept. That is
   the right answer on this Thor: its boot image was changed to switch the NPU on, and the entry has another name there (`remoteproc_cdsp`). Nothing else changed and the NPU service went on.
   What it cannot show is a Thor with the entry switched off: that is step 3.
3. **One Thor with the NPU switched off by its boot chain: done, 2026-12-05.** The boot image from before that Thor's own change went back on for one boot:
   its NPU entry is the factory one, the boot chain wrote "no" into it, there was no NPU processor, and the loader
   waited for one. Then, each started from a PC through AYN's root service as a whole file from the Download folder, four and a half minutes into the
   boot (the way the Thor settings menu was then thought to start them; it does not, see "Thor settings' Run script as Root"):
   - the check script: "this Thor has a switched-off NPU, and the unlock is made for exactly this";
   - the check module: "the NPU is there and switched off (status = "no"); this module could switch it on. Nothing done", and not kept;
   - the switch-on script (the build with the note and crash-dump mode moved before the module, before the wait above was added): "ON" within three
     seconds. The kernel created `32300000.remoteproc-cdsp`, Qualcomm's driver took it, TrustZone accepted the signed firmware, FastRPC opened its channel
     to the NPU, the loader attached late and started nothing;
   - the self-test, with `Lossless.dll` from the Download folder, against four earlier runs with the NPU on by the other method: the generated
     picture bit for bit the same (checksum `d4dfc9c6`, 36.6 dB), the vector unit exact, the tensor unit wrong in the same six places with about as many
     wrong values (9054 of 113.2 million at 32 channels; 8807 to 9091 before), the times within 2 % (11.2, 19.3 and 27.4 ms for 2x, 3x and 4x to 120 fps;
     11.3, 19.6 and 27.8 before).

   No restart, and nothing in the kernel's log beyond what a normal NPU start prints. Then the cDSP was stopped and the Thor's own boot image put back, with a second restart.
   The same day at 22:04Z the same three steps were launched interactively from the Thor settings menu on another boot with the factory
   NPU entry, with the same answers (see "The whole unlock from the menu" above).
   Not done: a game with frame generation on a Thor switched on this way. The start-up wait was added after this run: its way of finding the helper was
   tried on the Thor as root (it finds a running process by its command line, and not itself), but not against the helper, which only runs in a boot's
   first minute. The two-minute floor covers that minute either way.
4. **Other owners:** the check script first, from as many firmware versions as possible. Then the unlock with a few volunteers.
   Ready, not started (2026-12-05): check 2 also says whether the unlock's module fits the firmware, by comparing the checksums the vendor's own modules
   carry for the kernel's interface with the module's (it answered "yes" on the Thor tested, in four seconds, and "no", naming both, with one checksum and one name made wrong). Started
   from the menu, check 2 did nothing (above). Check 3 is check 2 packed for the menu, reading the same things; it needs the file in the
   Download folder and puts its report there. Its stand-in run is above, and started interactively from the menu it wrote its whole report, with the
   NPU on and again on a boot with it switched off (where it said "yes" to the module's fit as well; above). The page for volunteers is `docs/VOLUNTEERS.md`,
   the reports go into `docs/REPORTS.md`, and a template call for volunteers is in `docs/drafts/`, with a place for the file still to be chosen.
5. **The app: done, 2026-12-06.** Check, Switch on and Self-test run from it, and it ran all three from the factory NPU state (above). It does
   not switch the NPU on again after a restart: the owner taps Check and Switch on once per boot.
