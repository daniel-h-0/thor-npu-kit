# App architecture

For installation, controls and interpreting results, see the [owner guide](../app/README.md). This page describes the 0.3.3 source.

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

## Evidence

The [probe](../app/probe/README.md) established service access on the test firmware. Version 0.1.0 ran Check and Self-test with the cDSP already running. The 0.2 series introduced the dual-screen layout and fixed PNG decoding for older reports. [Historical observations](LAB.md#both-screens-on-this-thor-2026-12-06) predate 0.3.0. On 2026-12-06 version 0.3.1 ran Check 4 and Self-test 4 with the cDSP already running, and 0.3.2 ran Check (eligible), Switch on and Self-test from the original disabled state on a restarted Thor; 0.3.3 then showed its two display fixes (the confirmation scrolled into view, the switch-on answer without its prefix) on that boot. Both check-4 reports and the 0.3.1 self-test report are [fixtures](../app/test/fixtures/) the parser tests read.

Not yet tried on hardware: interrupted runs, the single-screen fallback on a one-screen layout, and the exported scripts run from Download. Nothing starts automatically at boot.
