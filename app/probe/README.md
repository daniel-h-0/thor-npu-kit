# Root-Service Developer Probe

Standalone diagnostic APK (`thornpu.probe`) built separately from Thor NPU Kit. It requests **zero Android permissions**, uses a throwaway signing key, and verifies the two assumptions behind the [main app's root path](../../docs/APP.md):

1. **Binder reachability:** Can an ordinary app talk to AYN's `PServerBinder` service (the backend for **Thor settings → Run script as Root**)? Runs one fixed, read-only check: `echo "$(id) $(getenforce)"`.
2. **File-backed output:** Can root append multi-line output (`id`, `getenforce`, `uname -r`) into a file pre-created in the app's private directory so the app can read full reports without storage permissions?

## Build and run

Requires the standard [build prerequisites](../../docs/BUILD.md#development-apk).

```powershell
pwsh -File app/probe/build.ps1                                # offline; prints APK SHA-256
adb install app/probe/out/thornpu-probe.apk
adb shell am broadcast -f 32 -n thornpu.probe/.ProbeReceiver  # runs with screen off; prints result
adb uninstall thornpu.probe
```

The broadcast receiver requires Android's `DUMP` permission (ADB or system only), preventing other apps from triggering it. You can also run the same test interactively from the **NPU probe** launcher activity.

## Reading the output

Line 1 identifies the app and device; line 2 reports the service check:

| Outcome | Meaning |
|---|---|
| `ANSWERED: uid=0(root) ...` | **Pass** — the app path reaches root as expected |
| `EMPTY REPLY` | Service returned nothing (possible silent refusal; compare with an ADB control) |
| `OTHER REPLY` | Replied without uid 0 |
| `NO ACCESS` | Android refused the `ServiceManager` lookup (not yet tried with **Force SELinux** on, where the refusal could show as `NO ACCESS` or `NO SERVICE`) |
| `NO SERVICE` | Lookup succeeded, but `PServerBinder` is not visible to apps |
| `REFUSED` | Binder transaction failed |

When the lookup succeeds, the file-channel check reports `WORKS`, `FAILED`, or `not tried`. Passing requires SELinux permissive (**Force SELinux** off in Thor settings), which is also a prerequisite for the NPU unlock itself.
