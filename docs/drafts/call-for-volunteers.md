# Draft: call for volunteers (NOT POSTED)

For the owner to review, change and post where they choose (a Thor forum, subreddit or Discord). Two things are still missing before it can go
anywhere: a public place for `thor-npu-check.sh` (the project is private and local today), and where people should send their reports. Both are
marked `<...>`.

---

**AYN Thor owners: a five-second, read-only check to help switch on the Thor's NPU**

The Thor's chip has an NPU, a processor made for AI work, and the Thor switches it off at every start: the chip comes marked as having a partly good
NPU. On my Thor it now switches on through AYN's root service (the one behind "Run script as Root"), with nothing flashed, and frame generation runs on it (Lossless
Scaling's, with my own copy of the DLL). My Thor is rooted and I ran most tests from a PC, then all of it again from the settings menu, starting with the NPU switched off;
the method is built to need neither root nor a PC, but no Thor without root has tried it yet.

Before anything is handed out, I'd like to see how other Thors look: which firmware versions are out there, whether the chips carry the same flags,
and whether the unlock would fit each firmware.

If you'd like to help:

1. Get `thor-npu-check.sh` from `<link>` into the Thor's Download folder (the folder itself, name ending in `.sh`).
2. Thor settings → **Run script as Root** → pick the file → confirm. A window shows lines going past and closes by itself; the answer is not in it.
3. Post the text of `thor-npu-check.txt`, which appears in the Download folder (open it with Files), `<where>`.

It only reads: it changes nothing, installs nothing and sends nothing anywhere. It is a short text file you can read before running it. The report
holds the model, the firmware and kernel versions, the chip's type, whether the bootloader is locked, the system's security mode, and the NPU's
state. It holds no serial number and no account.

Not for the Thor Lite: it has another chip.

Later I'll ask a few people to try the unlock itself. It only lasts until the next restart. These chips can have small faults in the NPU, and a test
that comes with it shows whether frame generation works on yours.
