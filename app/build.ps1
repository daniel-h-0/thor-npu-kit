#Requires -Version 7.0
# Offline development build. Always rebuild the native inputs before hashing or signing.
# -Qairt <folder of Qualcomm's QAIRT 2.52.0.261104 SDK>: the app carries QNN's runtime, which the Upscaling demo runs on (without it the tab says
# so). Its AI Stack License (section 1) allows distributing it in object code as part of an application, with its copyright and notice files
# intact (section 2b): they go into the APK beside it (assets\licenses). Nothing of it is in this repository.
# Every file of the APK is a part of app\licenses\index: tools\licences.py writes the APK's NOTICE.txt and licence texts from it, and checks
# the signed APK against it.
# -Keystore <the release key's .p12, where the maintainer keeps it>: sign with the release key instead of the local development key.
# apksigner asks for its password in this console (nothing here takes, stores or prints it). The key file is read where it is, never
# copied, and the build fails, deleting the APK, unless the signed APK carries exactly the release certificate below (docs/BUILD.md).
param([string]$Python = 'python', [string]$Ndk = '', [string]$Qairt = '', [string]$Keystore = '', [string]$KeyAlias = 'thornpukit', [string]$IntakeUrl = 'https://thor-npu-intake.thornpukit.workers.dev')
$ErrorActionPreference = 'Stop'
if ($IntakeUrl -and $IntakeUrl -notmatch '^https://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9._~/-]*)?$') {
    throw "-IntakeUrl must be a plain https:// URL (got: $IntakeUrl)"
}
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
# The release key's certificate, as apksigner verify --print-certs prints its SHA-256 (docs/BUILD.md, "Release key").
$ReleaseCertificate = '18c925478d058ae1bb082029a7948365362e7649d51d30006e318190f3784b23'
# The app's id on Android. The manifest's package stays the classes' Java package (thornpu.app, which 0.7.2 and earlier also took as the
# id); aapt2 renames the id and keeps each class name full, so the activity is thornpu.app.MainActivity under either id.
$AppId = 'io.github.daniel_h_0.thornpukit'
if ($Keystore) {
    # Before the build's long steps: a refusal costs nothing.
    if ($KeyAlias -notmatch '^[a-z0-9_-]{1,32}$') { throw "KeyAlias: lower-case letters, digits, '_' and '-' only (1 to 32)." }
    $Keystore = (Resolve-Path -LiteralPath $Keystore).Path
    if (-not (Test-Path -LiteralPath $Keystore -PathType Leaf)) { throw "-Keystore: $Keystore is not a file." }
    for ($d = Split-Path $Keystore; $d; $d = Split-Path $d) {
        if (Test-Path -LiteralPath (Join-Path $d '.git')) { throw "-Keystore: $Keystore is inside the git work tree at $d. The release key stays outside every repository." }
    }
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
        throw '-Keystore: run the build in a console window, with nothing piped or redirected: apksigner asks there for the password and does not echo it.'
    }
}
. "$repo\tools\android.ps1"
. "$repo\tools\engine.ps1"
$jdk = Resolve-HostJdk
function J([string[]]$p) { @(ConvertTo-JdkPath $jdk $p) }
if ($Keystore -and $jdk -eq 'WSL') {
    wsl.exe --exec test -r (J $Keystore)
    if ($LASTEXITCODE) { throw "-Keystore: WSL, where this build's JDK is, cannot read $(J $Keystore). Use a drive WSL mounts: fixed drives are; a USB drive may need 'sudo mount -t drvfs E: /mnt/e' in WSL first." }
}
Confirm-Engine
$sdk = Resolve-AndroidSdk
if (!$Ndk) { $Ndk = Join-Path $sdk 'ndk\28.2.13676358' }
$Ndk = (Resolve-Path -LiteralPath $Ndk).Path
& "$repo\module\build.ps1" -Ndk $Ndk
& $Python -X utf8 "$repo\module\pack.py"
if ($LASTEXITCODE) { throw 'Module packing failed' }
& "$repo\selftest\build.ps1" -Ndk $Ndk -Engine $Engine
& $Python -X utf8 "$repo\selftest\pack.py" $Dsp
if ($LASTEXITCODE) { throw 'Self-test packing failed' }
& "$repo\demo\build.ps1" -Ndk $Ndk -Engine $Engine -Qairt $Qairt
$buildTools = Get-Item -LiteralPath "$sdk\build-tools\35.0.0"
$platform = Join-Path $sdk 'platforms\android-35\android.jar'
$aapt2 = Join-Path $buildTools.FullName 'aapt2.exe'
$zipalign = Join-Path $buildTools.FullName 'zipalign.exe'
foreach ($p in $aapt2, $zipalign, $platform) { if (-not (Test-Path -LiteralPath $p)) { throw "missing: $p" } }

$out = Join-Path $PSScriptRoot 'out'
$assets = Join-Path $out 'assets'; $gen = Join-Path $out 'gen'; $classes = Join-Path $out 'classes'; $tests = Join-Path $out 'test-classes'; $dex = Join-Path $out 'dex'
$lib = Join-Path $out 'lib'; $licences = Join-Path $out 'licenses'
foreach ($d in $assets, $gen, $classes, $tests, $dex, $lib) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory -Force -Path $d | Out-Null }

# ---- This device's capability query (native\dspinfo.c): the app's own native library, loaded only in ProbeService's process
$cc = Get-ChildItem "$Ndk\toolchains\llvm\prebuilt\*\bin\clang.exe" | Select-Object -First 1 -ExpandProperty FullName
if (-not $cc) { throw "no clang under $Ndk" }
$probe = Join-Path $lib 'arm64-v8a\libthornpu_probe.so'
New-Item -ItemType Directory -Force -Path (Split-Path $probe) | Out-Null
& $cc --target=aarch64-linux-android31 -std=gnu11 -O2 -fPIC -shared -s -Wall -Wextra -Werror '-Wl,-z,max-page-size=16384' -o $probe `
    (Join-Path $PSScriptRoot 'native\dspinfo.c') -ldl
if ($LASTEXITCODE -ne 0) { throw "the probe library failed to build: $LASTEXITCODE" }
# ---- QNN in this app (native\qnncheck.c): the demos' helper's own upscaler check (demo\check.c with demo\net.c, unchanged, built with the
# helper's flags), loaded only in ProbeService's process. It links nothing of Qualcomm's: it loads the QNN runtime the app carries at run time.
$qnnCheck = Join-Path $lib 'arm64-v8a\libthornpu_qnn.so'
& $cc --target=aarch64-linux-android31 -std=gnu11 -O2 -ffp-contract=off -fPIC -shared -s -Wall -Wextra -Wno-unused-parameter -Wno-unused-function `
    '-Wl,-z,max-page-size=16384' -I (Join-Path $repo 'selftest') -I (Join-Path $repo 'demo') -o $qnnCheck `
    (Join-Path $PSScriptRoot 'native\qnncheck.c') (Join-Path $repo 'demo\check.c') (Join-Path $repo 'demo\net.c') -lm -ldl
if ($LASTEXITCODE -ne 0) { throw "the QNN check library failed to build: $LASTEXITCODE" }

# ---- the files the app runs, and their hashes
$files = @()
foreach ($n in 'thor-npu-check.sh', 'thor-npu-on.sh', 'thor-npu-test.sh') {
    $f = Join-Path $repo "dist\$n"
    if (-not (Test-Path -LiteralPath $f)) { throw "dist\$n is missing: build it first (module\pack.py, selftest\pack.py)" }
    $files += Get-Item -LiteralPath $f
}
# Share the identity and loader checks with the packed scripts.
$includes = @{ 'demo.sh' = 'identity'; 'status.sh' = 'loader' }
foreach ($f in Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'assets') -Filter '*.sh') {
    $t = [IO.File]::ReadAllText($f.FullName)
    $include = $includes[$f.Name]
    $markers = [regex]::Matches($t, '@(IDENTITY|LOADER)@')
    if (!$include -and !$markers.Count) { $files += $f; continue }
    if (!$include -or $markers.Count -ne 1 -or $markers[0].Value -cne "@$($include.ToUpperInvariant())@") { throw "Unexpected include in $($f.Name)" }
    $body = [IO.File]::ReadAllText((Join-Path $repo "scripts\$include.sh")).TrimEnd("`n")
    $g = Join-Path $gen $f.Name
    [IO.File]::WriteAllText($g, $t.Replace($markers[0].Value, $body), [Text.UTF8Encoding]::new($false))
    $files += Get-Item -LiteralPath $g
}
$files += Get-ChildItem -LiteralPath (Join-Path $repo 'demo\nets') -Filter '*.net'
# The live demos' helper and the engine's DSP library: binary, so not checked for line ends
$binary = @((Get-Item -LiteralPath (Join-Path $repo 'demo\out\thor-npu-demo')), (Get-Item -LiteralPath $Dsp))
$native = @()
# QNN's runtime: QAIRT 2.52.0.261104's files, the ones the reference times were measured with (docs/APP.md), checked byte for byte. The three ARM
# libraries are the app's native libraries (lib/arm64-v8a, extracted at install, where an app may load code from and no app may write); the
# helper copies them from there (app\assets\demo.sh). The V73 skel, which the DSP loads, is a file of the work folder as before.
$qnn = [ordered]@{
    'lib\aarch64-android\libQnnHtp.so'              = '1f39073711e87bca212fef7a1d3dc21a5aa18ba4ab60f2750639eff4e6bfbb52'
    'lib\aarch64-android\libQnnHtpPrepare.so'       = '4687fda3c4aef8793bdcd0d768d06572c6c4184f4b15782be6beec857bfe3cb8'
    'lib\aarch64-android\libQnnHtpV73Stub.so'       = 'da8cabab7a39987b95f406f91c811a8aeb5bbe7762b34bf2c5194eac3a3a1ea0'
    'lib\hexagon-v73\unsigned\libQnnHtpV73Skel.so'  = 'e62cfd3e822b8a4ac06350f419912180ac4a3f2d3538e09e62874dfcedb92c44'
}
if ($Qairt) {
    $root = (Resolve-Path -LiteralPath $Qairt).Path
    foreach ($rel in $qnn.Keys) {
        $f = Get-Item -LiteralPath (Join-Path $root $rel)
        if ((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower() -ne $qnn[$rel]) { throw "$rel is not QAIRT 2.52.0.261104's" }
        if ($rel -like 'lib\aarch64-android\*') { $native += $f } else { $binary += $f }
    }
}
$rows = foreach ($f in @($files) + $binary) {
    if ($f -notin $binary -and (Get-Content -LiteralPath $f.FullName -Raw) -match "`r") { throw "$($f.Name) has Windows line ends" }
    Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $assets $f.Name)
    $h = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
    "        {`"$($f.Name)`", `"$h`"},"
    "  $h  $($f.Name)" | Write-Host
}
$nativeRows = foreach ($f in $native) {
    $h = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
    "        {`"$($f.Name)`", `"$h`"},"
    "  $h  lib/arm64-v8a/$($f.Name)" | Write-Host
}
$version = ([xml](Get-Content -LiteralPath (Join-Path $PSScriptRoot 'AndroidManifest.xml') -Raw)).manifest.versionName
$commit = (git -C $repo rev-parse --short=12 HEAD).Trim()
if ((git -C $repo status --porcelain -- app demo scripts module selftest tools LICENSES | Out-String).Trim()) { $commit += ' (with changes not yet committed)' }
New-Item -ItemType Directory -Force -Path (Join-Path $gen 'thornpu\app') | Out-Null
@"
package thornpu.app;

/** Made by app/build.ps1: the app's version, the unlock repository's commit, and the sha256 of every file the app puts into its work folder. */
final class BuildInfo {
    static final String VERSION = "$version";
    static final String COMMIT = "$commit";
    static final String ENGINE = "$EngineRevision";
    static final String DSP = "$DspSHA256";
    /** Whether the app carries Qualcomm's QNN runtime (app/build.ps1 -Qairt), which the Upscaling demo runs on. */
    static final boolean QNN = $(if ($Qairt) { 'true' } else { 'false' });
    /** Optional HTTPS intake worker URL baked at build time (app/build.ps1 -IntakeUrl https://...); empty disables online send while keeping preview/copy/share. */
    static final String INTAKE_URL = "$IntakeUrl";
    /** Public CC0 community dataset repository linked from the Contribute screen. */
    static final String DATASET_URL = "https://github.com/daniel-h-0/thor-npu-data";
    static final String[][] ASSETS = {
$($rows -join "`n")
    };
    /** QNN's ARM libraries, the app's native libraries (empty without QNN): name and sha256. */
    static final String[][] NATIVE = {
$($nativeRows -join "`n")
    };

    private BuildInfo() {}
}
"@ | Set-Content -LiteralPath (Join-Path $gen 'thornpu\app\BuildInfo.java') -Encoding utf8NoBOM

# ---- the licence notices: NOTICE.txt, this build's copy of app\licenses\index and every licence text its parts name (QAIRT's from the SDK),
# into out\licenses, which goes into the APK as assets/licenses/ (added below, not by aapt2: aapt2 on Windows names the files of an assets
# subfolder with a backslash, which Android's asset manager does not find). Not files the app runs, so not in BuildInfo.ASSETS.
Remove-Item -LiteralPath $licences -Recurse -Force -ErrorAction SilentlyContinue
$licArgs = @('build', $out, '--version', $version, '--commit', $commit)
if ($Qairt) { $licArgs += @('--qairt', $root) }
& $Python -X utf8 "$repo\tools\licences.py" @licArgs
if ($LASTEXITCODE) { throw 'the licence notices failed' }

# ---- the report parser's tests (plain Java, on this PC)
$src = Join-Path $PSScriptRoot 'java\thornpu\app'
Invoke-JdkTool $jdk javac (@('--release', '8', '-encoding', 'UTF-8', '-d', (J $tests)) + (J @((Join-Path $src 'BootPolicy.java'), (Join-Path $src 'Report.java'), (Join-Path $src 'Png.java'), (Join-Path $src 'Device.java'), (Join-Path $src 'DspInfo.java'), (Join-Path $src 'QnnCheck.java'), (Join-Path $src 'Nets.java'), (Join-Path $src 'Licences.java'), (Join-Path $src 'Slots.java'), (Join-Path $src 'SavedName.java'), (Join-Path $src 'Submission.java'), (Join-Path $src 'SubmitClient.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\BootPolicyTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\ReportTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\DeviceTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\DspInfoTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\QnnCheckTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\LicencesTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\SlotsTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\SavedNameTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\SubmissionTest.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\SubmitClientTest.java')))) 'test compilation failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.ReportTest', (J (Join-Path $PSScriptRoot 'test\fixtures'))) 'the report parser tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.BootPolicyTest') 'the startup tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.DeviceTest') 'the identity tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.DspInfoTest') 'the DSP answer tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.QnnCheckTest') 'the QNN check tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.SlotsTest') 'the frame-generation slot tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.SavedNameTest') 'the saved-name tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.LicencesTest', (J $licences), (J (Join-Path $PSScriptRoot 'licenses\index'))) 'the licence list tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.SubmissionTest', (J (Join-Path $PSScriptRoot 'test\fixtures'))) 'the submission serializer tests failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.SubmitClientTest') 'the submit client tests failed'

# ---- the APK
$res = Join-Path $out 'res.zip'
& $aapt2 compile --dir (Join-Path $PSScriptRoot 'res') -o $res
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed: $LASTEXITCODE" }
$base = Join-Path $out 'base.apk'
& $aapt2 link --manifest (Join-Path $PSScriptRoot 'AndroidManifest.xml') -I $platform -R $res -A $assets --auto-add-overlay `
    --rename-manifest-package $AppId -o $base
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed: $LASTEXITCODE" }

$sources = @((Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'java') -Filter '*.java' -Recurse).FullName) + @((Get-ChildItem -LiteralPath $gen -Filter '*.java' -Recurse).FullName)
Invoke-JdkTool $jdk javac (@('--release', '8', '-encoding', 'UTF-8', '-Xlint:all', '-Xlint:-options', '-classpath', (J $platform), '-d', (J $classes)) + (J $sources)) 'javac failed'
$cls = (Get-ChildItem -LiteralPath $classes -Filter '*.class' -Recurse).FullName
Invoke-AndroidD8 $jdk $buildTools.FullName (@('--release', '--min-api', '31', '--lib', (J $platform), '--output', (J $dex)) + (J $cls))

# (without -Qairt, as CI builds it, the app carries no QNN runtime: its name says so)
$unaligned = Join-Path $out 'unaligned.apk'; $aligned = Join-Path $out 'aligned.apk'
$signed = Join-Path $out ("thor-npu-$version" + $(if ($Qairt) { '' } else { '-noqnn' }) + '.apk')
Copy-Item -LiteralPath $base -Destination $unaligned -Force
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open($unaligned, [IO.Compression.ZipArchiveMode]::Update)
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $dex 'classes.dex'), 'classes.dex') | Out-Null
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $probe, 'lib/arm64-v8a/libthornpu_probe.so') | Out-Null
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $qnnCheck, 'lib/arm64-v8a/libthornpu_qnn.so') | Out-Null
    foreach ($f in $native) { [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f.FullName, "lib/arm64-v8a/$($f.Name)") | Out-Null }
    foreach ($f in Get-ChildItem -LiteralPath $licences -File) {
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f.FullName, "assets/licenses/$($f.Name)") | Out-Null
    }
} finally { $zip.Dispose() }
& $zipalign -P 16 -f 4 $unaligned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed: $LASTEXITCODE" }

Remove-Item -LiteralPath $signed -Force -ErrorAction SilentlyContinue
if ($Keystore) {
    # The release key, where it is kept. apksigner asks for the password in this console (PKCS12: one password for the store and the key).
    Invoke-AndroidApkSigner $jdk $buildTools.FullName @('sign', '--ks', (J $Keystore), '--ks-type', 'PKCS12', '--ks-key-alias', $KeyAlias,
        '--out', (J $signed), (J $aligned))
} else {
    $keyDir = Join-Path $PSScriptRoot '.signing'; New-Item -ItemType Directory -Force -Path $keyDir | Out-Null
    $key = Join-Path $keyDir 'throwaway.keystore'
    if (-not (Test-Path -LiteralPath $key)) {
        Invoke-JdkTool $jdk keytool @('-genkeypair', '-keystore', (J $key), '-alias', 'thornpu', '-keyalg', 'RSA', '-keysize', '3072', '-validity', '3650',
            '-storepass', 'android', '-keypass', 'android', '-dname', 'CN=Thor NPU (throwaway key)') 'keytool failed'
    }
    Invoke-AndroidApkSigner $jdk $buildTools.FullName @('sign', '--ks', (J $key), '--ks-key-alias', 'thornpu', '--ks-pass', 'pass:android',
        '--key-pass', 'pass:android', '--out', (J $signed), (J $aligned))
}
Invoke-AndroidApkSigner $jdk $buildTools.FullName @('verify', (J $signed))
$certificates = @(Get-AndroidApkCertificates $jdk $buildTools.FullName $signed)
if ($Keystore -and -not (Test-ApkCertificate $certificates $ReleaseCertificate)) {
    Remove-Item -LiteralPath $signed -Force
    throw "The signed APK's certificate is $($certificates -join ', '), not the release key's $ReleaseCertificate (docs/BUILD.md): another key file or alias. The APK is deleted."
}
& $Python -X utf8 "$repo\tools\licences.py" check $signed --qnn $(if ($Qairt) { 'yes' } else { 'no' })
if ($LASTEXITCODE) { throw 'the licence check failed: a file of the APK, or a licence text, is not as app\licenses\index says' }

if ($Qairt) { "build: with QNN (QAIRT 2.52.0.261104's runtime and its licence files inside)" }
else { "build: without QNN (no -Qairt): Check QNN and the Upscaling demo say the runtime is missing" }
$permLines = @((& $aapt2 dump permissions $signed) -split "`r?`n" | Where-Object { $_ -match 'uses-permission' })
$allowed = @("uses-permission: name='android.permission.INTERNET'", "uses-permission: name='android.permission.RECEIVE_BOOT_COMPLETED'")
if ($permLines.Count -ne $allowed.Count -or (Compare-Object $allowed @($permLines | ForEach-Object { $_.Trim() }) -CaseSensitive)) {
    throw "unexpected permission list: $($permLines -join ', ')"
}
"permissions verified: INTERNET and RECEIVE_BOOT_COMPLETED"
$badging = (& $aapt2 dump badging $signed | Out-String)
if ($badging -notmatch "(?m)^package: name='$([regex]::Escape($AppId))' ") { throw "the APK's id is not $AppId" }
if ($badging -notmatch "(?m)^launchable-activity: name='thornpu\.app\.MainActivity' ") { throw 'the launcher activity is not thornpu.app.MainActivity' }
($badging -split "`r?`n" | Select-String -Pattern '^(package|minSdkVersion|targetSdkVersion|launchable-activity)') -join "`n"
$z = [IO.Compression.ZipFile]::OpenRead($signed)
try {
    "assets: " + (($z.Entries | Where-Object FullName -like 'assets/*' | ForEach-Object Name) -join ', ')
    "native: " + (($z.Entries | Where-Object FullName -like 'lib/*' | ForEach-Object FullName) -join ', ')
} finally { $z.Dispose() }
"certificate: $($certificates -join ', ') ($(if ($Keystore) { 'the release key' } else { 'the local development key in app\.signing' }))"
Get-FileHash -LiteralPath $signed -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $signed" }
