# Help test the AYN Thor's NPU

The AYN Thor's chip has an NPU, a processor made for AI work, and the Thor switches it off at every start. The chip comes marked as having a partly good
NPU. This project is working on a way for any owner to switch it on, without rooting, without a PC and without flashing anything, for things like
frame generation. It has worked on one Thor, started through AYN's root service, the one behind the Thor's own "Run script as Root". That Thor is
rooted and most tests were driven from a PC; the check, the switch-on and the self-test also ran from that menu there, with the NPU switched off at
the start as on any Thor. A Thor without root has not tried any of it yet.

Before anything is handed out, it has to know how other Thors look. That is what this check is for.

## The check (about five seconds, reads only)

It reads a few facts about your Thor and writes them into one text file. It changes nothing, installs nothing, starts nothing, and sends nothing
anywhere. Only its answer file is left behind.

You need an AYN Thor. The Thor Lite has another chip, and this is not for it. You do not need root, a PC or an unlocked bootloader.

1. Put `thor-npu-check.sh` into the Thor's Download folder itself (not a folder inside it), by downloading it on the Thor or copying it over USB.
   Its name has to end in `.sh`.
2. Open **Thor settings** (AYN's own settings app), choose **Run script as Root**, and pick `thor-npu-check.sh`.
3. The Thor asks whether to run it, and warns that you should only run scripts you trust. This one only reads. It is a short text file, and you can
   read it before you run it: the lines starting with `#: ` are the check itself. Confirm.
4. A window opens and shows the file's lines going past (most of them start with `#`), and it closes by itself when they have all been sent. That
   window does not show the answer. The answer is `thor-npu-check.txt`, which is in the Download folder a few seconds later: open it with the Files app.

Please send back the whole text of `thor-npu-check.txt`.

If no `thor-npu-check.txt` appears within half a minute: make sure the file is in the Download folder itself and its name ends in `.sh`, and if it
was opened and saved in an editor, download it again (the check runs only if it is whole). Then run it again. If it still does not appear, please say
so: that is worth knowing too.

Why the file looks the way it does: "Run script as Root" hands a file to AYN's root service one line at a time, each line on its own. So every line
of the check is marked as a comment except one, and that one finds the file in the Download folder and runs the marked lines as one script, only if
they are exactly the ones it was made with.

## What the answer file holds

- the model, the Android version, and the firmware's and the kernel's versions
- the chip's type and its "partly good" flags
- whether the bootloader is locked or unlocked, and which of its two slots is in use
- how the check was started (as root, by which service) and the system's security mode (SELinux)
- the NPU's entry in the system, the processors the system knows about, where the NPU's firmware is, and the state of the NPU's loader
- whether the kernel accepts modules, and whether the unlock's kernel module would fit this firmware

It holds no serial number, no account, no network or location, no file names of yours and no list of your apps.

## What the answer means

| Answer | Meaning |
|---|---|
| "this Thor has a switched-off NPU, and the unlock is made for exactly this." | What is expected on most Thors |
| "there is a switched-off NPU, but the unlock would refuse: ..." | The line says why. If your firmware's kernel interface is not the one the unlock was built for, your firmware needs a build of its own, and your report is exactly what that needs |
| "this Thor's NPU is switched on already." | Something on this Thor switched it on before, such as a changed boot image |
| "no NPU entry was found." | Not a Thor this is made for |

## What comes after

Later, a few volunteers will be asked to try the unlock itself. It switches the NPU on until the next restart. A restart always brings the normal Thor
back, because nothing of the system is changed on storage: the unlock keeps only its module, a note and its report, in folders of its own. It has run on one Thor so far, so it is not handed out yet.
