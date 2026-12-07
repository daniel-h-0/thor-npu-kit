# Off-Thor harmlessness and analytics: audit

**A record of 8a0dc5a (app 0.4.1).** Its proposed changes 1 to 4 are built since (the identity check in every script and in demo.sh, the
app's gate and This device, apps 0.4.2 to 0.6.1); 5 and 6 are not. For what the source does now, see [Findings](../FINDINGS.md) and the
[app design](../APP.md).

2026-12-07, offline, the source at 8a0dc5a (app 0.4.1). Nothing was changed and the Thor was not touched. This was written for the owner's
direction of 2026-12-07 (typed in the Coordinator's session at 09:36Z): "oriented to be harmless to any in all non-Thor devices which
incidentally run it, and to expose the fullest suite of analytic features we can offer to other compatible QCOM devices, despite only
offering the unlock to Thor".

Where each claim comes from:
- **[source]**: read in this repository.
- **[measured]**: measured here on the PC.
- **[local evidence]**: another workspace test on this Thor.
- **[unverified]**: nobody has established it yet.

## Summary

- **No fail-open in the switch-on chain [source].** Every value it cannot read becomes "unknown", and "unknown" refuses. The kernel
  module also refuses unless it finds exactly the switched-off entry it was made for.
- **Three paths have no Thor identity check at all [source].**
  - The self-test script needs only root and a running processor at `32300000`.
  - The app's Self-test and both demos need only the root service and that running processor.
  - The app's state read (`status.sh`, as root) runs at every app start, before any identity check.

  On a non-Thor device with root, or with AYN's root service, these run root code. Two of them, the self-test and the demos, also load
  code onto the DSP. None of them is destructive, but each is a "load or start" off the Thor.
- **Switch-on is identity-gated by one property, `ro.product.model = "AYN Thor"` [source].** The module's kernel checksums identify
  the generic Android 13 / 5.15 module interface, not the Thor. So below the script, the module's real device guard is its device-tree
  check.
- **Several messages assume a Thor (wrong message only).**
  - On any phone whose cDSP runs, the check answers "RESULT: running" ("this Thor's NPU is on already"), and switch-on answers "ON:
    the NPU was on already".
  - The self-test says "Switch it on first".
  - The app says "No root access ... Force SELinux in Thor settings" and offers to save the root scripts to Download.

## 1. Everything that writes, loads, starts or switches, and what gates it today

### The scripts (run as root from Thor settings > Run script as Root, or by the app through `go.sh`)

| Path | What it does | Gate today | Off the Thor |
|---|---|---|---|
| **Check** (`scripts/thor-npu-check.in.sh`) | Only reads. It writes its report beside itself, else in Download, else in `/data/local/tmp` (lines 6-8), then chmod 664 and chown to the folder's owner (line 10) | uid 0 | It runs and reports. `decide()` returns `running` before it looks at the model (`preflight.sh:68-69`), so a non-Thor phone with a running cDSP gets "this Thor's NPU is on already". **Wrong message only** |
| **Switch on**, before its gate (`thor-npu-on.in.sh:5-30`) | The lock `mkdir /dev/thor-npu-on` (tmpfs, removed by the trap) and its report file. It waits for the NPU loader and for 120 s of uptime | uid 0 | Harmless |
| **Switch on**, its gate (`:31-36`, `preflight.sh:65-93`) | Proceeds only on `eligible` or `offline`. `running` exits 0 with "ON: the NPU was on already". Anything else stops | `model = "AYN Thor"` (the only identity field); entry `remoteproc-cdsp@32300000` with compatible `qcom,kalama-cdsp-pas`; SELinux Permissive (Enforcing blocks, unreadable means unknown); `cdsp.mdt` present; kernel `5.15.*android13-8`. For `eligible` also: processor absent, entry status `no`, modules allowed, the four kernel symbols, and the vendor modules' checksums equal to the unlock's (unreadable means unknown) | Refused with "this is not an AYN Thor". If the cDSP runs, it prints "ON: the NPU was on already" and exits 0: **wrong message only**, nothing written. **No fail-open found** |
| **Switch on**, after the gate (`:40-95`) | `/data/local/thor-npu` (boot marker, warning note, the decoded `.ko`); crash-dump mode off; `insmod`; remoteproc `recovery` set to enabled; `state` set to start | The gate above, re-run by the script itself, plus checksums of the module and checks after each write (tested: `test_activation_aborts_before_start`) | Not reached |
| **Module** (`module/thor_npu.c:59-76`) | Changes the entry's status word and creates the device | Node path, compatible and status exactly `no`; anything else means nothing is done. The loader also checks the module's interface checksums, which are those of Android 13's frozen 5.15 interface (comment, lines 15-17) and so fit any such kernel | On a phone whose cDSP entry is `okay`: EEXIST, nothing done. A kalama device whose bootloader also writes `no` would be switched on by a hand-run `insmod`. Only the script's model check prevents that |
| **Self-test** (`thor-npu-test.in.sh`) | The lock `/dev/thor-npu-test` (trap); report and picture beside itself or in Download, with chmod and chown; a private folder `/data/local/thor-npu-test.*` (removed at exit); copies `Lossless.dll` if it is beside the script. Runs `thor-npu-test` as root, which loads `libthorflow_skel.so` (V73) onto the cDSP, `dlopen`s the firmware's own `libQnnHtp.so`, and on soc_id 603/604 only bind-mounts a fake soc_id in its own child's private mount namespace (`tensor_unit.c:142-153`) | uid 0 and a remoteproc `32300000.*` that is running (lines 26-27). **No identity check** | With root and a running cDSP at that address it **runs everything: a mutation (root code, DSP loads, temporary files)**. Without a running cDSP it tells a non-Thor owner to "Switch it on first (thor-npu-on.sh)": **wrong message** |

### The app (`thornpu.app`)

| Path | What it does | Gate today | Off the Thor |
|---|---|---|---|
| **Root service lookup** (`Root.java:29-30`) | `ServiceManager.getService("PServerBinder")`, read only | None needed | On a device without the service, every root call fails, so nothing runs as root [source] |
| **State read** (`MainActivity.java:172-175`, then `readStatus()`, then `Work.status():78-84`) | At every app start or resume, `status.sh` runs as root. It only reads and writes `status.txt` in the app's folder | **None before the root call.** The model is learned only from `status.sh`'s own output | Wherever PServerBinder exists (other AYN models: [unverified]), it **runs as root at once** |
| **Check** button | `go.sh check` runs the check above | Root service reachable, no step running, no demo (`:674-679`) | As the check script above |
| **Switch on** button | `go.sh on` runs switch-on above | A Check of this boot with exit 0 and RESULT `eligible` or `offline` (`Report.canActivate:49-55`, `Work.start:110-111`); Permissive; NPU not running (`:680-682`); then the script's own gate again | Model-gated twice. No fail-open found |
| **Self-test** button | `go.sh test` runs the self-test above | Root service reachable, `npu_processor = running`, no lock (`:683`). **No identity check** | Runs wherever the root service exists and the cDSP runs |
| **Demos** (`demo.sh`, then `thor-npu-demo serve` as root) | Removes `/data/local/thor-npu-demo.*` (`demo.sh:11`) and copies into a private folder there (removed at the end). Creates `/dev/thor-npu-demo.lock`, which is left in `/dev` until a restart (`serve.c:591`). It may join the top-app cpuset and sets a uclamp floor on itself (`serve.c:531-580`), both ending with its process. Loads the engine's DSP library or QNN onto the cDSP | `blocked()`: state read, root service reachable, NPU running, no step, a QNN build for upscaling, a DLL for frame generation (`:445-468`). **No identity check** | As Self-test |
| **Save scripts to Download** (`:1086-1117`) | On a tap only. Writes the three scripts through MediaStore Downloads and deletes only the app's own earlier copies. Offered in the steps card whenever the root service is unreachable (`:488`, `:672`), and always in Settings (`SettingsView:52`) | The user's tap | This is exactly what every non-AYN phone is shown, with the text "If Force SELinux is on in Thor settings..." (`:601-604`). Not a system change, but it puts root scripts in Download on phones they are not for |
| **Choose / Remove Lossless.dll** | Copies the picked file into the app's folder, or deletes it | The user's tap | App folder only |
| **Probe APK** (`app/probe`, not in the app or `dist/`) | Asks the root service for `id`, `getenforce` and `uname` and writes then deletes a file in its own folder. Its receiver is protected by DUMP | Not shipped | Read only |

The report files that root creates, chmods and chowns in Download or `/data/local/tmp` are known, and covered by the open
symlink-hardening offer. No new ask.

### By device class [source, with the open questions marked]

| Device | App today | Scripts today |
|---|---|---|
| Android phone, no root service, no root | The lookup finds nothing, so nothing runs as root. It shows "No root access" in Thor wording and offers Save scripts. Nothing is written outside the app's folder unless Save scripts is tapped | Cannot run (uid 0 needed) |
| Another Snapdragon, rooted with Magisk | As above (the app never asks `su`) | Run by hand with `su`: Check reports (with the wrong "running" wording if its cDSP is up). Switch on refuses, or prints "ON: ... on already" if the cDSP runs. **The self-test runs** if a processor named `32300000.*` is running (that this address holds on other SoCs: [unverified]) |
| Another Snapdragon, unrooted | As with no root service | Cannot run |
| Unrooted Thor-like device (model "AYN Thor", no root service) | Nothing runs as root | Cannot run |
| Another AYN model (Odin 2, Portal) | Whether it has PServerBinder and Run script as Root: [unverified]. **If it does:** `status.sh` runs as root at every start, Check runs, Switch on refuses (model), and **the self-test and both demos run as root** if its cDSP at `32300000` runs | If the menu exists: as for a rooted Snapdragon |

The most concrete harm path today is another AYN model with the same root service: root code and DSP loads on a device the Kit is not
for. Nothing there is destructive, and switch-on stays refused.

## 2. Analytics on other Qualcomm devices

What could run as an ordinary app, without root:

- **SoC:** `Build.SOC_MANUFACTURER` and `Build.SOC_MODEL` (API 31, the app's minimum), and `ro.board.platform`. Whether an app may read
  `/sys/devices/soc0/*` varies by vendor policy [unverified].
- **HTP generation:**
  - from a SoC-to-generation table (a convention, [unverified] device by device);
  - better, from the DSP itself: FastRPC's capability query (`remote_handle_control`, `DSPRPC_GET_DSP_INFO`). It gives the architecture
    version, HVX, VTCM size, HMX and unsigned-PD support. Its attribute numbers are in Qualcomm's open-source FastRPC (BSD), so our own
    declarations need no SDK header. It loads no code onto the DSP. It has not been tried on any device [unverified].
- **cDSP and FastRPC from an app:** `libcdsprpc.so`, declared with `<uses-native-library android:required="false">`. **[local evidence]**
  R&D's qnnprobe (`tools/thor-npu/droiddeck/neural/qnnapp`) did exactly this on this Thor. It loaded QNN HTP from its own APK in an
  untrusted_app process, and every case was byte for byte at the root helper's times (2026-12-07 00:52Z and 04:34Z). SELinux was
  **permissive only**; enforcing is untried anywhere.
- **QNN HTP in the app:**
  - The Kit app carries QNN today only as assets for the root helper, which copies them under `/data/local`.
  - An in-app path needs them as native libraries (`extractNativeLibs`, as qnnprobe did) and a JNI piece around `demo/net.c`.
  - qnnprobe used the Kit's loader unchanged. If `net.c`, `net.h`, `qnn_htp.h` or `qnn_abi.h` must change, R&D is told first.
- **The tensor-unit fault scan** uses the firmware's own QNN (`/vendor` `libQnnHtp.so`), not the Kit's, and needs root today: it runs
  inside the root self-test, and the 603/604 workaround bind-mounts. What gates it is whether the firmware's QNN can be used, not the
  generation.
  - As an ordinary app it could use the app's own QNN for a bundled generation.
  - Whether apps may load a vendor's QNN depends on that vendor's public libraries [unverified].
- **The vector-unit exactness test and the frame generation demo** use `libthorflow_skel.so`, the Kit's own V73 build of the external
  engine.
  - The exactness answers come from Qualcomm's simulator for that build (`selftest/exact/make.py`).
  - Another generation needs its own build, its own simulator answers and proof on that hardware. Without hardware they stay V73 only.
- **The upscaling demo** prepares its networks on the device with `libQnnHtpPrepare.so`, which serves every generation and is
  already in the APK. Each further generation needs its own stub and skel.

**What each further generation costs [measured, QAIRT 2.52.0.261104 here]**:

| Generation | Stub | Skel | Deflated in the APK |
|---|---|---|---|
| V68 | 0.81 MB | 13.39 MB | 4.70 MB |
| V69 | 0.81 MB | 13.43 MB | 4.71 MB |
| V73 (carried today) | 0.81 MB | 13.43 MB | 4.71 MB (in the 0.4.1 APK: 0.30 + 4.40) |
| V75 | 0.81 MB | 13.41 MB | 4.72 MB |
| V79 | 0.81 MB | 13.64 MB | 4.77 MB |
| V81 | 0.84 MB | 14.63 MB | 5.16 MB |
| V85 | 0.89 MB | 14.50 MB | not measured (similar) |

- The 0.4.1 APK is 43.9 MB, 36.5 MB of it `libQnnHtpPrepare.so`.
- V68, V69, V75 and V79 together add about 18.9 MB, giving about 63 MB, or about 57 MB more once unpacked on a device.
- The licence allows object code inside an app; the README says so already.

**Where a generation is not carried**, the app would say: "This device's NPU is Vxx; this build carries V73 only. What we found: the
SoC, whether the cDSP is there and reachable, and its capabilities."

**Exact or approximate stays per device.** Each device gets its own scan. The finding about layers over 16 channels belongs to this
one unit and is not a general claim.

## 3. Testing "harmless" without other hardware

- **The verdict matrix** (`tests/test_guards.py:26-43`) has no non-Thor model row today. Add one: another model with a running cDSP
  must not come out `running` (today it does), and every other model must come out neither `eligible` nor `offline`.
- **Whole-script refusals:** run the packed switch-on and self-test scripts with every Android path rerouted, `/dev` included. Fake
  `id`, `getprop`, `uname`, `getenforce`, `insmod` and `pgrep`, and give an uptime of at least 120 s.
  - Assert the refusal's reason line, not only the exit code: a script can stop earlier at `id -u`, its `/dev` lock or the uptime wait.
  - Assert that nothing appears under `data/local`, that `insmod` is never called, and that nothing is written to remoteproc `state`,
    `recovery` or `download_mode`.
  - For the self-test, assert that it stops before `mktemp`.
- **Device-class fixtures** (getprop, soc0, device tree, remoteproc, kernel, root service present or not): a generic SM8550 phone, an
  SM8650 phone, another AYN model, an unrooted Thor, a stock Thor, and a Thor with the NPU on.
- **The app:** move the gate into a pure class (identity from the `Build` fields, plus the state read) with JVM tests beside
  `ReportTest`. Make one choke point: `Root.run` refuses unless that identity passed, with a test for it.
- **QEMU:**
  - `tests/emulator/run.py` already runs the module in the Thor's own kernel with device-tree variants: a stock Thor, already on,
    other entries. It needs the Thor's kernel image, which is not in the repository. A phone's `okay` entry is the "already on" case.
  - QEMU cannot emulate the cDSP or FastRPC, so the DSP-side analytics need real devices (volunteers).

## Proposed changes, lowest risk first

1. **Tests only** (offline). The rows and refusal tests from section 3. Some fail today because they describe the gaps, so they land
   with the fixes in 2 and 3.
2. **The scripts.** These change the packed files, hence the APK. Afterwards, one Thor slot to run Check (which should still read
   `running`) and Self-test, with no switch-on.
   - (a) `decide()` checks identity first: anything that is not an AYN Thor gets a new result, `not-thor`, before `running`. The app
     already refuses switch-on for anything other than `eligible` or `offline`.
   - (b) The self-test gets the same gate before `mktemp`. Off the Thor it says it is for the AYN Thor and does nothing else.
   - (c) No "this Thor" wording off the Thor.
   - (d) **The owner's call:** stricter identity than the model.
     - We know these fields from one unit only: `ro.product.manufacturer = AYN`, soc0 `QCS_KALAMAP`, soc_id 603 (the tensor test also
       accepts 604).
     - Each field added lowers the chance of a look-alike passing, but risks refusing Thor units or revisions we have never seen.
     - My default would be the manufacturer only, with the soc0 fields shown in the report but not required.
3. **The app.** A new APK, then one Thor slot: open it, read the state, and see the steps and demos enabled as before.
   - (a) Identity from `Build.MANUFACTURER` and `Build.MODEL`, without root, before any root call. `Root.run` refuses unless that
     passed.
   - (b) Self-test and both demos also require the Thor identity.
   - (c) Off the Thor, the screen says the Kit is read-only on this device and why. There is no Force SELinux or "No root access" text,
     and no Save scripts offer unless it is marked as for the AYN Thor.
4. **A read-only analytics card for any device.** New code; R&D is told first if `net.c` and the rest are touched.
   - It shows the SoC, the generation, the cDSP and FastRPC (the capability query), and an in-app QNN load where the generation is
     carried.
   - QNN moves from assets to native libraries plus `uses-native-library libcdsprpc.so`. The root helper could then load them from the
     app's native library folder, so nothing is carried twice.
   - It needs one Thor slot (the query and the in-app load under the Thor's SELinux) and volunteers for other devices. Enforcing
     SELinux stays an open question until someone tries it.
5. **More generations** (about 4.7 MB each), only once 4 works on V73. The vector-unit exactness test and frame generation stay V73
   until someone with the hardware proves another build.
6. **Not recommended now:** a machine check inside the kernel module, for example the device tree's model string. It needs a new
   module and a switch-on test with a restart's risk on the Thor, and the script's gate already covers it.

## What one read-only Thor slot would settle

Read through adb, without root, and with nothing changed:

- `ro.product.manufacturer`, `brand`, `device` and `board.platform`;
- `/proc/device-tree/model` and `compatible`;
- the soc0 fields;
- `Build.SOC_MODEL` as an app sees it;
- whether an untrusted app may read `/sys/devices/soc0/soc_id` and see `/dev/fastrpc-*`;
- whether `libcdsprpc.so` is listed in `/vendor/etc/public.libraries.txt`.

## What needs other hardware or owners

- Whether other AYN models have the root service.
- Other SoCs' cDSP address and generation.
- In-app QNN and the FastRPC query under enforcing SELinux.
