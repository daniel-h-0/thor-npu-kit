# Developer probe for AYN’s root service

This optional diagnostic answers two questions about the [app’s root access](../../docs/APP.md). It is separate from the kit. See [build prerequisites](../../docs/BUILD.md). It requests no permissions. The package id (`thornpu.probe`) and the signing key
are throwaways.

1. Can an installed app reach AYN's root service, PServerBinder, the one behind Thor settings > Run script as Root? The probe asks
   it for one fixed, read-only command, `echo "$(id) $(getenforce)"`, and shows what came back or what stopped it.
2. Can a whole report come back? Root appends `id`, `getenforce` and `uname -r` into a file the app created first, and the app
   reads the file.

```powershell
pwsh -File app/probe/build.ps1                                   # offline; prints the APK's sha256
adb install app/probe/out/thornpu-probe.apk
adb shell am broadcast -f 32 -n thornpu.probe/.ProbeReceiver     # the screen stays off; the answer is the result data
adb uninstall thornpu.probe
```

The first line identifies the app and device. The next line reports one of these outcomes.

| Answer | Meaning |
|---|---|
| `ANSWERED: uid=0(root) ...` | The app path works (the only pass) |
| `EMPTY REPLY` | The service answered nothing: a silent refusal of this caller looks like this, so compare with a control from adb |
| `OTHER REPLY` | An answer without root |
| `NO ACCESS` | Android refused the service lookup |
| `NO SERVICE` | The lookup worked, but the service is not visible to apps |
| `REFUSED` | The call itself failed |

When the lookup succeeds, the file channel reports `WORKS`, `FAILED` or `not tried`. A pass holds for a Thor with SELinux permissive, which is
the unlock's own precondition anyway. The tested Thor had “Force SELinux” off. Its factory default is unverified.

The receiver accepts only senders holding `DUMP` (adb, the system), so no other app can trigger it. The app screen (`NPU probe`)
asks the same question when the owner taps Ask.
