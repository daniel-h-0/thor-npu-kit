# App architecture

For installation, controls and interpreting results, see the [owner guide](../app/README.md). This page describes the 0.4.0 source.

## From a tap to a report

1. [Work](../app/java/thornpu/app/Work.java) copies the three packed scripts and two helpers into private `files/run`. It checks their SHA-256 values against the build manifest and replaces stale copies.
2. [Root](../app/java/thornpu/app/Root.java) locates AYN’s PServerBinder service. Each command is one line, capped at 200 characters. The service returns a single line. Root access depends on the firmware and security policy even though the manifest requests no permissions.
3. [status.sh](../app/assets/status.sh) writes device state into an app-created file. The app checks for uid 0 and the completion marker. The header uses the matching remote processor’s state for “on.” A device-tree entry alone cannot establish that it is running.
4. Check writes a versioned result. [MainActivity](../app/java/thornpu/app/MainActivity.java) enables Switch on only after a successful eligible or offline check from the current boot, with SELinux permissive and the NPU not yet on. Work checks the report again before launch. The privileged activation script runs the shared [preflight](../scripts/preflight.sh) itself.
5. [go.sh](../app/assets/go.sh) reads the packed body from the verified private file and runs it in a detached session. The packed file becomes the script’s own path so it can locate its payload and report. Menu builds instead find their body in Download. Exporting does not link the two sets of results.
6. The step appends to `<step>.log`. Its final `##EXIT` marker closes the run. [Report](../app/java/thornpu/app/Report.java) parses human-readable text, retaining access to the complete report. An unsuccessful tensor test and a successful motion test can appear together.

## Lifecycle

The start record contains a boot identifier and wall-clock start time. On resume the app reads status, recovers an active log and distinguishes a saved result from an interrupted operation. Monitoring limits are 2 minutes for Check, 6 for Switch on and 15 for Self-test. The limits do not kill a root process. Activation and self-test each use a directory lock under `/dev`.

The activity owns the results view and a lower-panel Android Presentation. Dual mode expects one non-default presentation candidate with the Thor lower panel’s 1080 × 1240 dimensions. This is a geometry heuristic. Other layouts fall back to one screen. The presentation closes when the activity stops.

## Live demos

The upper screen's **Frame generation** and **Upscaling** tabs are [DemoPage](../app/java/thornpu/app/DemoPage.java)s.

1. **Start.** Work verifies [demo.sh](../app/assets/demo.sh), the helper `thor-npu-demo` ([demo/](../demo/)), the engine's DSP library, both [networks](../demo/nets/) and, in a build with `-Qairt`, QNN's four runtime libraries against the build's hashes. It then runs `demo.sh <app uid>` through Root.
2. **demo.sh** refuses while a helper, Switch on or Self-test runs (go.sh refuses while a helper runs). It copies those files and a chosen `Lossless.dll` into a private root folder under `/data/local` and starts `thor-npu-demo serve` there, detached. The folder is removed when the helper ends.
3. **The helper** ([serve.c](../demo/serve.c)) makes `demo.sock` in the app's private folder, which it holds open so a renamed folder can't redirect it. It serves one connection whose peer has the app's uid and ends on its close, on BYE, after 30 quiet seconds or on a refused frame. It holds a lock while it runs. Each NPU call has a watchdog. It runs on the faster cores of its cpuset, with a clock floor for its own threads (uclamp). AYN's root service runs on cores of its own choosing, and the helper would otherwise inherit them.
4. **The protocol** is [proto.h](../demo/proto.h), mirrored in [DemoLink](../app/java/thornpu/app/DemoLink.java): fixed 224-byte messages on a SEQPACKET socket. The pictures go through one shared memory block (a sealed memfd the app makes and hands over with HELLO). It holds two input banks, two output banks and a truth picture. [DemoSession](../app/java/thornpu/app/DemoSession.java) sends one job at a time.
5. **Frame generation** ([FgRenderer](../app/java/thornpu/app/FgRenderer.java)): each screen refresh is a slot, taken from Choreographer's vsync and the display's period, and the surface asks for 120 Hz. Game frame N is drawn at its slot and its brightness goes to the helper. The helper runs the [lsfg-hexagon](https://github.com/daniel-h-0/lsfg-hexagon) engine for every timestamp the multiplier needs and returns the motion as half floats. The screen lags two game frames. A generated frame is drawn on the GPU by LSFG's generate step at its timestamp T: four motion candidates, weighted by exp of the third region's weights and by 1 − T or T. If its motion is late the game frame shows again and is counted (no frame is ever made without the NPU's motion).
6. **Upscaling** ([UpRenderer](../app/java/thornpu/app/UpRenderer.java)): the scene at 1080p, its 2×2 mean at 540p, that picture's brightness to the helper. The helper runs the network on Qualcomm's QNN runtime from QAIRT 2.52, which the app carries ([net.c](../demo/net.c)), never on the Thor's own 2022 QNN. It loads the runtime only from its own folder and checks after each network that every QNN library in the process came from there. It creates the HTP device, holds a performance vote (the highest clock corner, DCVS off, RPC polling) for as long as it runs, and gives the network its input and answer in memory shared with the DSP (rpcmem), so QNN copies nothing. That is the NPU upscaler of the DroidDeck work (nnupd), call for call. The weights keep their own numbers: 8 bits with a scale for each output channel. Once a second the 1080p brightness goes along for scores. The two demos never share a helper process: the engine holds the DSP's fast memory (VTCM) from the start of a session to its end.

**Measured on one Thor (2026-12-06), helper and engine from a root shell with a C client** (`thor-npu-demo serve-check`, [selfcheck.c](../demo/selfcheck.c); the upscaler's answers and times also with `thor-npu-demo upscale-check` beside nnupd's own self-test, 23:58Z, the Thor cool and nothing else on the NPU). The client sends frames as the app does: one every multiplier's worth of 120 Hz refreshes, none while the last frame on its bank has no answer, for 3 seconds at each multiplier. An answer is due when the first frame generated from it is: multiplier + 1 refreshes after its frame.

| What | Result |
|---|---|
| Frame generation, 1080p, full flow | NPU 11.3 ms a game frame at 2× (16.7 ms budget), 19.8 ms at 3× (25), 27.7 ms at 4× (33.3) |
| The helper at the app's pace | Keeps up at all three: no frame dropped, no answer late. Its own time a frame 12.2, 21.0 and 29.2 ms. An answer 12.3, 20.9 and 28.9 ms after its frame on average (longest 14.9, 24.0 and 31.9), due after 25, 33.3 and 41.7 ms |
| Before that | The first versions took 19.8 to 40.3 ms a frame, longer than a game frame, and would have fallen behind. Their CPU work ran on whatever core they landed on. The helper now runs on the faster cores with a clock floor, and uses NEON for the halving and the conversion (checked byte for byte against the plain code at every start). Making the six levels and copying them to the engine went from 4.6 to 0.33 ms |
| Generated frames, the generate step on the CPU from the helper's motion | 33.8 to 34.9 dB against the scene drawn at each timestamp, at every k/m of 2×, 3× and 4×; showing the frame before again: 18.1 to 23.0 dB |
| Upscaling on QAIRT 2.52 as the app carries it, beside the DroidDeck work's upscaler (nnupd) on the same 540p picture | The same answer byte for byte, both networks, in both orders (4 of 4) |
| QNN's execute alone for one 540p picture, mean of 49 after the first | FSRCNNX 16-0-4-1 2.25 ms, ArtCNN C4F16 1.68 ms. nnupd's own self-test, which times the same call, in the same minutes: 2.30 and 1.73 ms (mean of 50 with the first; about 2.30 and 1.72 without it). The helper's whole run with its two copies: 2.40 and 1.83 ms |
| The networks on the NPU against their own reference | Every layer within one level; 41.40 and 45.43 dB against the 1080p truth (the reference 41.39 and 45.38; bilinear 39.95) |
| The helper through its socket, upscale only (`serve-check`) | Both networks ready in 0.8 s; 2.25 and 1.70 ms a picture |
| The Thor's own QNN 2.0 (v2.0.1, 2022), which the upscaler does not use (the self-test's tensor test still does) | Refuses the networks' own numbers (error 1000 at the first convolution). With the bias given one scale it takes them but computes the first convolution up to 38 levels off. With one scale a layer (requantized) it runs them at 38.8 and 43.9 dB, in 7.3 and 3.9 ms |

Not yet tried on hardware:
- **The demo pages:** the Java link, the GPU shaders and the vsync schedule. The shaders compile and link under WebGL 2's GLSL ES 3.00 checker.
- **The app's way of starting the helper,** through AYN's root service, and the runtime libraries copied by demo.sh from the APK.
- **Frame generation through the helper as built now.** The upscale rows above ran this build (its cores from its cpuset's list, its socket bound relative to the folder it holds open). The frame generation rows ran an earlier build, before those two changes, the socket's ownership change and the move to QAIRT 2.52, which also touched the helper's session setup and cleanup. Frame generation has not run through this build.
- **The helper next to a running LSFG service** of another app. The measurements stopped that service first.

## Evidence

The [probe](../app/probe/README.md) established service access on the test firmware. Version 0.1.0 ran Check and Self-test with the cDSP already running. The 0.2 series introduced the dual-screen layout and fixed PNG decoding for older reports. [Historical observations](LAB.md#both-screens-on-this-thor-2026-12-06) predate 0.3.0. On 2026-12-06 version 0.3.1 ran Check 4 and Self-test 4 with the cDSP already running, and 0.3.2 ran Check (eligible), Switch on and Self-test from the original disabled state on a restarted Thor; 0.3.3 then showed its two display fixes (the confirmation scrolled into view, the switch-on answer without its prefix) on that boot. Both check-4 reports and the 0.3.1 self-test report are [fixtures](../app/test/fixtures/) the parser tests read.

Not yet tried on hardware: interrupted runs, the single-screen fallback on a one-screen layout, and the exported scripts run from Download. Nothing starts automatically at boot.
