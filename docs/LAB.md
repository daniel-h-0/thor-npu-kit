# Lab log · December 4–6, 2026

Historical record of experiments through app 0.3.3. The instructions, limits, file names and proposals below describe the builds of their day. Some references are to private test equipment or workspace scripts. For the current implementation see [Findings](FINDINGS.md) and the [app guide](../app/README.md).

State of 2026-12-05. One Thor was looked at (firmware `Thor_V1.0.0.377_20260206`). It is rooted and has its NPU on by another method. For the unlock's
test its boot image was put back for one boot to the one from before that change, in which the boot chain switches the NPU off as on any Thor. Everything
about a *stock* Thor below says where it comes from.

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
| State | **Works on one Thor with its NPU switched off by the boot chain (2026-12-05): started from a PC through AYN's root service as whole files, and again from the Thor settings menu itself, where the owner picked the check, the switch-on script and the self-test (below).** The packed builds also run when fed line by line as the menu does. Also in an emulator with the Thor's own kernel | Proven on one Thor since 2026-12-01 |

The Retroid Pocket 6 has a public unlock by the second kind of route ([rp6-npu-unlock](https://github.com/puzzled-pancake/rp6-npu-unlock)): a patched `dtbo` partition,
flashed from a PC. It shows that Qualcomm's signed NPU firmware starts on these chips.

## How the runtime route works

1. The script waits until Android's start-up has given up on the NPU's loader (below), and in any case until two minutes after the start.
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
| Frame generation | With the owner's own `Lossless.dll`: the frame between two known ones, against the true one; the time for 2x, 3x and 4x to 120 fps; 25 repeats | 36.6 dB (19.9 dB for the old frame again), 11 ms, 20 ms and 28 ms, always the same answer |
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

The owner started check 2 from the menu on 2026-12-05, and it left an empty report and nothing else. What the menu does was then read from AYN's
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
  seen at work on 2026-12-05 at 07:16:15Z, in the same millisecond as the process started (read by another session on this Thor; the strings
  checked again here). That file is not on the Thor looked at. On a rooted Thor this does harm: Magisk keeps its modules in `/data/adb`, and with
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
- the self-test (1,988 lines) ran whole, with the owner's `Lossless.dll` from the Download folder. It gave the same answers as before: picture checksum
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

**The menu itself, 2026-12-05 at 20:22Z.** The owner picked check 3 (that hash-checking build, the file in the Download folder) in Thor settings → Run
script as Root and confirmed. Its whole report was in the Download folder at 20:22:58Z, an ordinary file of that folder (mode 664, the folder's owner),
saying it was started as root in the root service's own context. It answered "this Thor's NPU is switched on already", which was right: that Thor's
own boot had started it. The check left nothing behind (no folder under `/dev`, no process), the root service was not restarted (it had run since the
boot), and the audit of `/data/adb` afterwards found nothing to repair.

**The whole unlock from the menu, with the NPU switched off, 2026-12-05 at 22:04Z.** The Thor was booted once with `thor_npu.py`'s `base` image (the
owner's word, given in this session: "Yes, I'll tap"): its NPU entry is the factory one, the boot chain wrote "no" into it, and the guarded boot start of
that Thor's own NPU work found no NPU processor and started nothing. Three minutes into that boot, with the crash recorder running, the owner picked
the three packed files in Thor settings → Run script as Root, one after the other, each in the Download folder:

- the check (22:04:22Z): "this Thor has a switched-off NPU, and the unlock is made for exactly this" (the unlock's module fits this kernel: yes);
- the switch-on script (22:04:38Z): "ON: the NPU is on until the next restart". The kernel created `32300000.remoteproc-cdsp`, Qualcomm's driver loaded
  the signed firmware, FastRPC opened its channel to the NPU, and the loader attached late and started nothing; `thor_npu` was loaded, nothing else;
- the self-test (22:05:13Z), with the owner's `Lossless.dll` from the Download folder: the vector unit exact at all three speeds, 11.5, 19.9 and 28.2 ms
  for 2x, 3x and 4x to 120 fps, 36.6 dB, the same picture checksum `d4dfc9c6` as every run before, and the tensor unit wrong in the same six places
  (8781 of 113.2 million values at 32 channels).

No restart, and nothing in the kernel's log beyond what a normal NPU start prints. Each report was an ordinary file of the Download folder when its
script was done. Then the cDSP was stopped and the NPU image put back with the one-shot boot guard, with a second restart (both restarts after the audit
of `/data/adb`, which found nothing to repair).

What the owner sees: the menu opens a window that shows each line as it sends it (here mostly the long `#BIN` lines of the payload, scrolling past) and
closes by itself when it has sent the last one. That window never shows the answer: the answer is only in the report in the Download folder. The owner
said so ("closes on completion too so no idea re: ON etc"), and the pages for owners now say where to look.

## An installed app can use the same root service (2026-12-05, 22:54Z)

The question for the app (`docs/APP.md`): can an ordinary installed app reach the service behind the menu? The throwaway probe (`app/probe`: no
permissions, signed with a throwaway key) was installed with `adb install`, asked once with the screen off (`am broadcast`), and uninstalled. The
owner said yes ("Yes, run it"), and the coordinating session gave the turn.

- **Control first**, through the proven adb path (`app_process`, adb's shell user): `uid=0(root) ... context=u:r:pservice:s0 Permissive`.
- **The app** (uid 10141, `untrusted_app`): the service lookup through `ServiceManager` worked (hidden API not refused at target SDK 33).
  The one-line reply came back from the call itself: `ANSWERED: uid=0(root) gid=0(root) groups=0(root) context=u:r:pservice:s0 Permissive`.
- **A whole report comes back**: the app created an empty file in its own folder, root appended three lines into it (`id`, `getenforce`,
  `uname -r`), and the app read all three back. That is how the app's steps will return their reports; no storage permission is needed.
- **SELinux**: the log shows `avc: denied { find } ... name=PServerBinder scontext=u:r:untrusted_app ... tcontext=u:object_r:default_android_service
  ... permissive=1`. With "Force SELinux" on, the app would be refused at the lookup. The unlock needs that switch off anyway (its scripts stop if
  it is on), so the app adds no condition. The app must say so plainly when the lookup fails.
- **Nothing disturbed**: pservice kept its pid (1456 before and after), the probe is gone (`pm path` empty), the temporary files are removed,
  Cocoon was in front with no game before and after, and no adb socket was left.

So the app can run every step itself and show each answer as it comes. The hand-off to the settings menu stays as the fallback, and the scripts
stay usable on their own.

**Self-test 3 (2026-12-05, from the app's code review).** The self-test used to fall back to `Lossless.dll` in the Download folder when none
lay beside it. Run from the app's own folder, that would hand a file any app may put into Download to a program running as root. The
self-test now reads `Lossless.dll` only from beside itself. From the menu that is the Download folder, so nothing changes there. Its program
and library inside are the same bytes as before (the packed payload is identical); only that line and the version in its first line
changed. It first ran on a Thor from the app (next section).

## The app on this Thor (2026-12-05, 23:56Z)

The app (version 0.1.0, placeholder id `thornpu.app`, throwaway key) was put on with `adb install` (workspace
`tools/thor-npu/unlock-test/install-app.ps1`). It was not started from the PC: the owner opened it. Afterwards the app's folder was read
as root from the PC (`app-result.ps1`, read-only). The Thor had its NPU switched on already (renamed image, cDSP running), with the resident
frame-generation service running and no game.

- **The state card**: `status.sh` ran as `uid=0`, `u:r:pservice:s0`, SELinux Permissive. The status read was whole (`end=1`).
- **The check** (23:56Z): it exited 0 and answered "this Thor's NPU is switched on already". The report lies beside the script in the app's folder.
- **Lossless.dll**: the owner picked it with the system file picker, and the app copied it into its own folder (7,521,280 bytes, readable
  only by the app).
- **The self-test** (23:58Z, self-test 3): it exited 0. Frame generation WORKS: 11.1, 19.2 and 27.3 ms for 2x, 3x and 4x to 120 fps; 36.6 dB;
  the picture checksum `d4dfc9c6`, the same as every run before. The tensor unit is wrong in the same six places (8847 of 113.2 million values at
  32 channels). The picture `thor-npu-test.png` lies in the app's folder. No lock was left behind.
- **Beside the resident service**: the self-test ran while the frame-generation service held its own session on the NPU. That service was idle,
  because no game was running. The service kept running through it, with the same pid and 1 h 52 min elapsed afterwards. So an owner who
  already has a service on the NPU need not stop it for the self-test, at least while no game runs.
- **Nothing disturbed**: pservice kept its pid (1456 at the install and afterwards), so the `/data/adb` audit was not needed. No adb socket was left.

The owner's report: the silicon grid looked right, but the flip-book did not appear. The self-test's picture was in the app's folder (912,229
bytes, readable by the app). It ends with an IEND chunk whose checksum is `00 00 00 00` instead of `ae 42 60 82`, read from the file on the
Thor. `frame.c` computed each chunk's checksum as `crc32(crc32(0, type), data, n)`, and zlib's `crc32()` returns 0 when it is handed no data,
which is the case for IEND. Desktop viewers ignore that, but Android's decoder can refuse the file. The log held no decoder line to prove it.
App 0.1.1 (installed 01:19Z) puts only IEND's fixed checksum right before decoding, and says why when a picture still cannot be shown.
`frame.c` is fixed for the next self-test build; test 3's packed file still writes the zero.

## Both screens on this Thor (2026-12-06)

App 0.2.0 (both screens, a Settings tab) was installed at 01:57Z, and the owner opened it. Passive captures of both panels (the
workspace's `scripts/capture_thor_screens.ps1`) showed two layout faults, and a read-only `dumpsys activity top` showed their cause in
the view tree:

- The header row's spacer, a plain `View` asked to wrap its content, took all the height it was offered (988 px). That left the results,
  which were drawn, in an area of zero height. So the upper screen showed only the header, halfway down.
- The tab labels kept a column's default width (match the parent). The first tab filled the row and squeezed the second into a column
  one letter wide, and that column's height left a gap above the steps.

0.2.1 (03:07Z) fixed both. The captures then showed every layout as intended:
- With both screens, the results are on the upper screen, and the steps and settings are on the lower one.
- Switched off in Settings, everything is on the upper screen in two tabs, and the lower screen goes back to Cocoon.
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
- **0.3.2, from the factory NPU state.** The Thor was booted once with the `base` image (factory NPU entry, boot chain wrote "no"). With the
  Thor handed over by the owner, the app's buttons were tapped from the PC (adb input on the lower screen): Check (`eligible`, also a fixture),
  Switch on ("ON" at 09:29:42Z, no restart) and Self-test 4 (frame generation WORKS, exit 0, checksum `d4dfc9c6`).
- **What the run showed.** The self-test's confirmation opened below the lower screen's edge, out of sight, and the switch-on's answer kept the
  script's `ON:` prefix. 0.3.3 scrolls the confirmation into view and drops the prefix; both were seen fixed on that boot.
- **Seen once.** Right after 0.3.3 was installed over the open app, Android reported "Cocoon isn't responding" (input to one of Cocoon's
  activities timed out) every few seconds until the next restart. Cocoon's process was paused at the time, as the Thor's own hidden-frame guard
  does to it while it is hidden. An install over the open app earlier that morning left no such report, so the cause is not proven.

The Thor's own boot image was put back with a restart afterwards, and the audit of `/data/adb` found nothing to repair.

## Test plan

1. **Emulator: done, 2026-12-04, 12 of 12 as wanted.** `tests/emulator/run.py` starts the Thor's own kernel in QEMU with the same switched-off entry. The module loads, changes the entry and the
   kernel creates the device. A second load, another chip, another status and a missing entry are refused with nothing changed. The check module changes nothing. Tried on two emulated processors,
   one of them with pointer signing, branch protection and memory tags.
2. **One Thor, check module only: done, 2026-12-04.** `thor_npu_check.ko`, loaded once through AYN's root service while the NPU was in use. The Thor's kernel (firmware 1.0.0.377) accepted the
   module and ran it, so its form, its checksums and its control-flow check are right there too. It answered "this device has no /soc/remoteproc-cdsp@32300000: nothing done" and was not kept. That is
   the right answer on this Thor: its boot image was changed to switch the NPU on, and the entry has another name there (`remoteproc_cdsp`). Nothing else changed and the NPU service went on.
   What it cannot show is a Thor with the entry switched off: that is step 3.
3. **One Thor with the NPU switched off by its boot chain: done, 2026-12-05.** The boot image from before that Thor's own change went back on for one boot
   (the owner's word: "Yes, run the test"): its NPU entry is the factory one, the boot chain wrote "no" into it, there was no NPU processor, and the loader
   waited for one. Then, each started from a PC through AYN's root service as a whole file from the Download folder, four and a half minutes into the
   boot (the way the Thor settings menu was then thought to start them; it does not, see "Thor settings' Run script as Root"):
   - the check script: "this Thor has a switched-off NPU, and the unlock is made for exactly this";
   - the check module: "the NPU is there and switched off (status = "no"); this module could switch it on. Nothing done", and not kept;
   - the switch-on script (the build with the note and crash-dump mode moved before the module, before the wait above was added): "ON" within three
     seconds. The kernel created `32300000.remoteproc-cdsp`, Qualcomm's driver took it, TrustZone accepted the signed firmware, FastRPC opened its channel
     to the NPU, the loader attached late and started nothing;
   - the self-test, with the owner's `Lossless.dll` from the Download folder, against four earlier runs with the NPU on by the other method: the generated
     picture bit for bit the same (checksum `d4dfc9c6`, 36.6 dB), the vector unit exact, the tensor unit wrong in the same six places with about as many
     wrong values (9054 of 113.2 million at 32 channels; 8807 to 9091 before), the times within 2 % (11.2, 19.3 and 27.4 ms for 2x, 3x and 4x to 120 fps;
     11.3, 19.6 and 27.8 before).

   No restart, and nothing in the kernel's log beyond what a normal NPU start prints. Then the cDSP was stopped and the Thor's own boot image put back, with a second restart.
   The same day at 22:04Z the same three steps were started from the Thor settings menu itself, by the owner's taps, on another boot with the factory
   NPU entry, with the same answers (see "The whole unlock from the menu" above).
   Not done: a game with frame generation on a Thor switched on this way. The start-up wait was added after this run: its way of finding the helper was
   tried on the Thor as root (it finds a running process by its command line, and not itself), but not against the helper, which only runs in a boot's
   first minute. The two-minute floor covers that minute either way.
4. **Other owners:** the check script first, from as many firmware versions as possible. Then the unlock with a few volunteers.
   Ready, not started (2026-12-05): check 2 also says whether the unlock's module fits the firmware, by comparing the checksums the vendor's own modules
   carry for the kernel's interface with the module's (it answered "yes" on the Thor tested, in four seconds, and "no", naming both, with one checksum and one name made wrong). Started
   from the menu by the owner, check 2 did nothing (above). Check 3 is check 2 packed for the menu, reading the same things; it needs the file in the
   Download folder and puts its report there. Its stand-in run is above, and started from the menu by the owner it wrote its whole report, with the
   NPU on and again on a boot with it switched off (where it said "yes" to the module's fit as well; above). The page for volunteers is `docs/VOLUNTEERS.md`,
   the reports go into `docs/REPORTS.md`, and a call for volunteers waits in `docs/drafts/` for the owner, with a place for the file still to be chosen.
5. **The app: done, 2026-12-06.** Check, Switch on and Self-test run from it, and it ran all three from the factory NPU state (above). It does
   not switch the NPU on again after a restart: the owner taps Check and Switch on once per boot.
