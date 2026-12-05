# Findings

State of 2026-12-04. One Thor was looked at (firmware `Thor_V1.0.0.377_20260206`). It is rooted and has its NPU on by another method, so everything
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
| State | **Works in an emulator with the Thor's own kernel (2026-12-04). Never run on a Thor** | Proven on one Thor since 2026-12-01 |

The Retroid Pocket 6 has a public unlock by the second kind of route ([rp6-npu-unlock](https://github.com/puzzled-pancake/rp6-npu-unlock)): a patched `dtbo` partition,
flashed from a PC. It shows that Qualcomm's signed NPU firmware starts on these chips.

## How the runtime route works

1. `thor_npu.ko` looks up the entry and refuses unless it is exactly the expected one and says "no".
2. It points that word at "ok" and asks the kernel to create the device. Qualcomm's own driver takes it from there.
3. The script then starts the NPU's processor, with automatic recovery on and crash-dump mode off.

**The known danger is step 3.** This kernel restarts the whole Thor when the NPU's firmware is refused. So the script writes a note to storage before it starts. If
the Thor comes back without anybody having asked for a restart, the next run says so and stops, and only a second run goes on.

## Not known

- Whether Qualcomm's driver accepts a device created this late. The emulator does not have that driver, so only a Thor can tell.
- How other units behave. The fault in the NPU may be different on each. The self-test (below) tells an owner.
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
So the test and the switch-on script start themselves again on their own and write to their report only. (For the switch-on script this has not been run on a Thor.)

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
3. **One Thor as it left the factory** (the stock boot image back for one test): the whole script, then FastRPC, then a game with frame generation.
4. **Other owners:** the check script first, from as many firmware versions as possible. Then the unlock with a few volunteers.
5. **Then** a small app: one button, and on again after a restart.
