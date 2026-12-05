#Requires -Version 7.0
# Builds the throwaway root-service probe offline (no Gradle, nothing downloaded): javac against the SDK's android.jar, D8, aapt2,
# zipalign, apksigner, all from the Android SDK already on this PC (through the workspace's toolchain helper). The signing key is a
# throwaway made here on first use (out\, not tracked): the real app's key is the owner's choice. Never contacts the Thor.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\..\..\scripts\android_build_toolchain.ps1')
$sdk = Resolve-AndroidSdk
$out = Join-Path $PSScriptRoot 'out'
$buildTools = Get-ChildItem -LiteralPath (Join-Path $sdk 'build-tools') -Directory | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1
$platform = Join-Path $sdk 'platforms\android-35\android.jar'
$aapt2 = Join-Path $buildTools.FullName 'aapt2.exe'
$zipalign = Join-Path $buildTools.FullName 'zipalign.exe'
foreach ($p in $aapt2, $zipalign, $platform) { if (-not (Test-Path -LiteralPath $p)) { throw "missing: $p" } }
$jdk = Resolve-HostJdk

$classes = Join-Path $out 'classes'; $dex = Join-Path $out 'dex'
foreach ($d in $classes, $dex) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory -Force -Path $d | Out-Null }

$base = Join-Path $out 'base.apk'
& $aapt2 link --manifest (Join-Path $PSScriptRoot 'AndroidManifest.xml') -I $platform -o $base
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed: $LASTEXITCODE" }

$sources = (Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'java') -Filter '*.java' -Recurse).FullName
Invoke-JdkTool $jdk javac (@('--release', '8', '-classpath', (ConvertTo-JdkPath $jdk $platform), '-d', (ConvertTo-JdkPath $jdk $classes)) +
    @(ConvertTo-JdkPath $jdk $sources)) 'javac failed'
$cls = (Get-ChildItem -LiteralPath $classes -Filter '*.class' -Recurse).FullName
Invoke-AndroidD8 $jdk $buildTools.FullName (@('--min-api', '31', '--lib', (ConvertTo-JdkPath $jdk $platform), '--output', (ConvertTo-JdkPath $jdk $dex)) +
    @(ConvertTo-JdkPath $jdk $cls))

$unaligned = Join-Path $out 'unaligned.apk'; $aligned = Join-Path $out 'aligned.apk'; $signed = Join-Path $out 'thornpu-probe.apk'
Copy-Item -LiteralPath $base -Destination $unaligned -Force
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open($unaligned, [IO.Compression.ZipArchiveMode]::Update)
try { [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $dex 'classes.dex'), 'classes.dex') | Out-Null } finally { $zip.Dispose() }
& $zipalign -P 16 -f 4 $unaligned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed: $LASTEXITCODE" }

$key = Join-Path $out 'throwaway.keystore'
if (-not (Test-Path -LiteralPath $key)) {
    Invoke-JdkTool $jdk keytool @('-genkeypair', '-keystore', (ConvertTo-JdkPath $jdk $key), '-alias', 'probe', '-keyalg', 'RSA', '-keysize', '2048',
        '-validity', '3650', '-storepass', 'android', '-keypass', 'android', '-dname', 'CN=NPU probe (throwaway)') 'keytool failed'
}
Invoke-AndroidApkSigner $jdk $buildTools.FullName @('sign', '--ks', (ConvertTo-JdkPath $jdk $key), '--ks-key-alias', 'probe', '--ks-pass', 'pass:android',
    '--key-pass', 'pass:android', '--out', (ConvertTo-JdkPath $jdk $signed), (ConvertTo-JdkPath $jdk $aligned))
Invoke-AndroidApkSigner $jdk $buildTools.FullName @('verify', (ConvertTo-JdkPath $jdk $signed))

$perm = (& $aapt2 dump permissions $signed | Out-String)
if ($perm -match 'uses-permission') { throw "the probe must request no permission:`n$perm" }
"permissions: none"
(& $aapt2 dump badging $signed | Select-String -Pattern '^(package|sdkVersion|targetSdkVersion|launchable-activity)') -join "`n"
Get-FileHash -LiteralPath $signed -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $signed" }
