# Thor NPU Kit

**Research, not a release.** The check, the unlock and the test below have worked on one Thor (2026-12-05; with that Thor's NPU switched off by its
boot chain, as on any Thor, and each started from the Thor's own settings menu). No other owner has tried them yet, so the unlock is not handed out.

The kit has three scripts (check, switch on, self-test) and an app that runs them with buttons, shows each answer, plays back the frames the
self-test made and draws the tensor unit's faulty places ([app/README.md](app/README.md)).

The AYN Thor (the Snapdragon 8 Gen 2 models) has an NPU, and it is switched off at every boot. The goal is to let any owner switch it on:

- **No root, no PC, no unlocking.** The Thor's own settings can run a script as root.
- **Nothing flashed.** The NPU is switched on in the running system only. A restart always brings back a normal Thor.

## Check your Thor (reads only)

1. Copy `thor-npu-check.sh` into the Thor's Download folder (the folder itself, with the name still ending in `.sh`).
2. Open **Thor settings** (AYN's own settings app), then **Run script as Root**, pick the file and confirm.
3. A window shows the file's lines going past and closes by itself; it does not show the answer. The answer is in `thor-npu-check.txt` in the Download
   folder (open it with the Files app). It says whether the NPU is there and switched off, and whether the unlock would fit this firmware.
   It holds the model, the versions and the chip's type, and no serial number or account.

For volunteers: [docs/VOLUNTEERS.md](docs/VOLUNTEERS.md).

## Switch the NPU on (not handed out yet)

`thor-npu-on.sh` runs the same way. It switches the NPU on until the next restart, and writes what happened to `thor-npu-on.txt` beside it (the
menu's window does not show it). If the Thor
started less than two minutes ago, it waits until then. On the Thor tested it said "ON" three seconds after it began.

## Test your NPU (once it is on)

`thor-npu-test.sh` runs the same way and takes about a minute. It answers two questions separately, because these chips can be good for one and not for the other:

1. **Can it do frame generation?** First it checks, to the last bit, the parts of the NPU that frame generation uses. If you put your own `Lossless.dll` (from
   Lossless Scaling) beside the script (from the menu: in the Download folder itself), it then makes a frame between two real ones, measures it, and saves the three side by side as `thor-npu-test.png`.
2. **Is there a fault anywhere else?** It checks the tensor unit, which AI models use and frame generation does not, and says how many values are wrong and where.

The report is `thor-npu-test.txt`. On the one Thor tested so far:

```
1. Vector unit and fast memory (what frame generation uses)
  at the highest speed: exact, all 120 answers (187 million values)
2. Frame generation itself, with your own Lossless.dll
  60 to 120 fps (2x): 11.3 ms of 16.7 ms a frame, longest 12.2: fast enough
  the generated picture: 36.6 dB from the truth (the old frame shown again: 19.9 dB; more is better): good
3. Tensor unit (what AI models use; frame generation does not)
  16 channels: exact, all 56.6 million values
  32 channels: 8969 of 113.2 million values WRONG (1 in 12626)

ANSWER
  Frame generation: WORKS on this NPU
  AI models:        a fault in the tensor unit: their results can be slightly wrong
```

## Before you want this

- **Your NPU may be faulty.** These chips are sold with a partly good NPU. On the one Thor tested so far, most calculations were exact, but one kind
  came out slightly wrong. Yours may be better or worse.
- **Unexplained restarts.** That Thor restarted by itself three times in its first days with the NPU on. The cause was never found. It has not happened since.
- **Nothing uses it by itself.** Apps have to be made for it.

## What is here

| Path | What it is |
|---|---|
| `scripts/thor-npu-check.sh` | The check, as written. The file to hand out is the packed one that `module/pack.py` builds into `dist/` (not in git): the source itself does nothing from the menu |
| `tools/menu_safe.py` | How every script is packed for "Run script as Root", which hands a file to AYN's root service one line at a time: one short line runs, and it runs the rest as one script |
| `docs/VOLUNTEERS.md` | The page for owners who run the check, and `docs/drafts/` a call for them, not posted |
| `docs/REPORTS.md`, `tools/report_row.py` | The reports sent back, one row each |
| `module/` | The kernel module that switches the NPU on, and its build (Android NDK only) |
| `scripts/thor-npu-on.in.sh` | The switch-on script. `module/pack.py` puts the module inside it |
| `tests/` | Checks of the built module that need no Thor, one of them in an emulator |
| `selftest/` | The test. No file of Qualcomm's and nothing of Lossless Scaling's is in it. It calls the copy of Qualcomm's QNN that is part of the Thor's own system, through a description of that interface written by hand (`qnn_abi.h`) |
| `app/` | The app: the three scripts from buttons, the Thor's state, the self-test's pictures and faulty places (`app/README.md`; built offline, no Gradle) |
| `docs/APP.md` | The app's plan and order |
| `docs/FINDINGS.md` | How it works, what is proven and what is not, and the test plan |

The module is GPL-2.0, as the kernel is. The test is GPL-3.0-or-later, as the frame generation engine in it is ([lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon)).
