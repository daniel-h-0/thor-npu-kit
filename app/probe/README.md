# Root-service probe (throwaway)

Answers one question for the app (`docs/APP.md`): can an installed app reach AYN's root service, PServerBinder, the one behind Thor
settings > Run script as Root? It asks the service for one fixed, read-only command, `echo "$(id) $(getenforce)"`, and shows what
came back or what stopped it. It requests no permissions. The package id (`thornpu.probe`) and the signing key are throwaways.

```powershell
pwsh -File app/probe/build.ps1                                   # offline; prints the APK's sha256
adb install app/probe/out/thornpu-probe.apk
adb shell am broadcast -f 32 -n thornpu.probe/.ProbeReceiver     # the screen stays off; the answer is the result data
adb uninstall thornpu.probe
```

The answer starts with one of these:

| Answer | Meaning |
|---|---|
| `ANSWERED: uid=0(root) ...` | The app path works |
| `NO ACCESS` | Android refused the lookup (hidden API) |
| `NO SERVICE` | The lookup worked, but the service is not visible to apps |
| `REFUSED` | The call itself failed |

The receiver accepts only senders holding `DUMP` (adb, the system), so no other app can trigger it. The app screen (`NPU probe`)
asks the same question when the owner taps Ask.
