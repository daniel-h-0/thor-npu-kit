# Findings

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
| Root without rooting | AYN's `pservice` runs commands as root for any app that asks. "Run script as Root" in the settings uses it, and so does the app OdinTools | **Tested here:** a plain, non-root user got `uid=0(root)`, and the check ran that way from start to end. (From a command line it takes a small Java program through `app_process`: `service call` does not reach this service) |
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
| State | **Works on one Thor with its NPU switched off by the boot chain, started as an owner would (2026-12-05).** Also in an emulator with the Thor's own kernel | Proven on one Thor since 2026-12-01 |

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

Started by a plain user through AYN's root service, as another owner does it, on 2026-12-04: the same answers with nothing else on the NPU, with another program holding
the NPU open (an idle frame generation service, which went on undisturbed), and without any `Lossless.dll`. A second tap while the first run is at work does nothing.
That service reads one line of a script's output and then closes the pipe, and the next line printed ends the script. The first version of the test died of it with an empty report.
So the test and the switch-on script start themselves again on their own and write to their report only. (The switch-on script ran that way on one Thor on 2026-12-05.)

What the tensor test had to learn about the Thor's own system, which is where it gets Qualcomm's software (QNN) from:

- It is version 2.0.1 of July 2022. Its function table is shorter than later ones (`selftest/qnn_abi.h`).
- It does not know the Thor's chip number (603) and stops. The test process gets a private view in which the number is 519, the phone version of the same chip. Nothing outside it sees that.
- It cannot build a convolution that also carries the optional parameters `dilation` and `group`.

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
   waited for one. Then, each started through AYN's root service from files in the Download folder, as an owner would, four and a half minutes into the boot:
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
   Not done: a game with frame generation on a Thor switched on this way. The start-up wait was added after this run: its way of finding the helper was
   tried on the Thor as root (it finds a running process by its command line, and not itself), but not against the helper, which only runs in a boot's
   first minute. The two-minute floor covers that minute either way.
4. **Other owners:** the check script first, from as many firmware versions as possible. Then the unlock with a few volunteers.
   Ready, not started (2026-12-05): check 2 also says whether the unlock's module fits the firmware, by comparing the checksums the vendor's own modules
   carry for the kernel's interface with the module's (it answered "yes" on the Thor tested, in four seconds, and "no", naming both, with one checksum and one name made wrong). Check 2 has only
   run with that Thor's NPU on (the switched-off boot was read by check 1), and every run was started from a PC through AYN's root service, never from
   the Thor settings menu itself. AYN's settings app looks up the picked file's own path (`RunScriptActivity`, `_data`), so the report should land beside it. The page for volunteers is `docs/VOLUNTEERS.md`,
   the reports go into `docs/REPORTS.md`, and a call for volunteers waits in `docs/drafts/` for the owner, with a place for the file still to be chosen.
5. **Then** a small app: one button, and on again after a restart.
