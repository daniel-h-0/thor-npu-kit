# Thor NPU unlock

**Research, not a release.** The check below is ready. The unlock works in an emulator with the Thor's own kernel, and has not run on any Thor yet.

The AYN Thor (the Snapdragon 8 Gen 2 models) has an NPU, and it is switched off at every boot. The goal is to let any owner switch it on:

- **No root, no PC, no unlocking.** The Thor's own settings can run a script as root.
- **Nothing flashed.** The NPU is switched on in the running system only. A restart always brings back a normal Thor.

## Check your Thor (reads only)

1. Copy `thor-npu-check.sh` onto the Thor.
2. Open Settings, then the Thor settings, then **Run script as Root**, and pick the file.
3. The answer is in `thor-npu-check.txt` beside it. It holds the model, the versions and the chip's type, and no serial number or account.

## Before you want this

- **Your NPU may be faulty.** These chips are sold with a partly good NPU. On the one Thor tested so far, most calculations were exact, but one kind
  came out slightly wrong. Yours may be better or worse.
- **Unexplained restarts.** That Thor restarted by itself three times in its first days with the NPU on. The cause was never found. It has not happened since.
- **Nothing uses it by itself.** Apps have to be made for it.

## What is here

| Path | What it is |
|---|---|
| `scripts/thor-npu-check.sh` | The check |
| `module/` | The kernel module that switches the NPU on, and its build (Android NDK only) |
| `scripts/thor-npu-on.in.sh` | The switch-on script. `module/pack.py` puts the module inside it |
| `tests/` | Checks of the built module that need no Thor, one of them in an emulator |
| `docs/FINDINGS.md` | How it works, what is proven and what is not, and the test plan |

The module is GPL-2.0, as the kernel is.
