#Requires -Version 7.0
# Offline development build. Always rebuild the native inputs before hashing or signing.
param([string]$Python = 'python', [string]$Ndk = '')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. "$repo\tools\android.ps1"
. "$repo\tools\engine.ps1"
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
& "$repo\demo\build.ps1" -Ndk $Ndk -Engine $Engine
$buildTools = Get-Item -LiteralPath "$sdk\build-tools\35.0.0"
$platform = Join-Path $sdk 'platforms\android-35\android.jar'
$aapt2 = Join-Path $buildTools.FullName 'aapt2.exe'
$zipalign = Join-Path $buildTools.FullName 'zipalign.exe'
foreach ($p in $aapt2, $zipalign, $platform) { if (-not (Test-Path -LiteralPath $p)) { throw "missing: $p" } }
$jdk = Resolve-HostJdk
function J([string[]]$p) { @(ConvertTo-JdkPath $jdk $p) }

$out = Join-Path $PSScriptRoot 'out'
$assets = Join-Path $out 'assets'; $gen = Join-Path $out 'gen'; $classes = Join-Path $out 'classes'; $tests = Join-Path $out 'test-classes'; $dex = Join-Path $out 'dex'
foreach ($d in $assets, $gen, $classes, $tests, $dex) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory -Force -Path $d | Out-Null }

# ---- the files the app runs, and their hashes
$files = @()
foreach ($n in 'thor-npu-check.sh', 'thor-npu-on.sh', 'thor-npu-test.sh') {
    $f = Join-Path $repo "dist\$n"
    if (-not (Test-Path -LiteralPath $f)) { throw "dist\$n is missing: build it first (module\pack.py, selftest\pack.py)" }
    $files += Get-Item -LiteralPath $f
}
$files += Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'assets') -Filter '*.sh'
$files += Get-ChildItem -LiteralPath (Join-Path $repo 'demo\nets') -Filter '*.net'
# The live demos' helper and the engine's DSP library: binary, so not checked for line ends
$binary = @((Get-Item -LiteralPath (Join-Path $repo 'demo\out\thor-npu-demo')), (Get-Item -LiteralPath $Dsp))
$rows = foreach ($f in @($files) + $binary) {
    if ($f -notin $binary -and (Get-Content -LiteralPath $f.FullName -Raw) -match "`r") { throw "$($f.Name) has Windows line ends" }
    Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $assets $f.Name)
    $h = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
    "        {`"$($f.Name)`", `"$h`"},"
    "  $h  $($f.Name)" | Write-Host
}
$version = ([xml](Get-Content -LiteralPath (Join-Path $PSScriptRoot 'AndroidManifest.xml') -Raw)).manifest.versionName
$commit = (git -C $repo rev-parse --short=12 HEAD).Trim()
if ((git -C $repo status --porcelain -- app demo scripts module selftest tools | Out-String).Trim()) { $commit += ' (with changes not yet committed)' }
New-Item -ItemType Directory -Force -Path (Join-Path $gen 'thornpu\app') | Out-Null
@"
package thornpu.app;

/** Made by app/build.ps1: the app's version, the unlock repository's commit, and the sha256 of every file the app puts into its work folder. */
final class BuildInfo {
    static final String VERSION = "$version";
    static final String COMMIT = "$commit";
    static final String ENGINE = "$EngineRevision";
    static final String DSP = "$DspSHA256";
    static final String[][] ASSETS = {
$($rows -join "`n")
    };

    private BuildInfo() {}
}
"@ | Set-Content -LiteralPath (Join-Path $gen 'thornpu\app\BuildInfo.java') -Encoding utf8NoBOM

# ---- the report parser's tests (plain Java, on this PC)
$src = Join-Path $PSScriptRoot 'java\thornpu\app'
Invoke-JdkTool $jdk javac (@('--release', '8', '-encoding', 'UTF-8', '-d', (J $tests)) + (J @((Join-Path $src 'Report.java'), (Join-Path $src 'Png.java'), (Join-Path $PSScriptRoot 'test\thornpu\app\ReportTest.java')))) 'test compilation failed'
Invoke-JdkTool $jdk java @('-cp', (J $tests), 'thornpu.app.ReportTest', (J (Join-Path $PSScriptRoot 'test\fixtures'))) 'the report parser tests failed'

# ---- the APK
$res = Join-Path $out 'res.zip'
& $aapt2 compile --dir (Join-Path $PSScriptRoot 'res') -o $res
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed: $LASTEXITCODE" }
$base = Join-Path $out 'base.apk'
& $aapt2 link --manifest (Join-Path $PSScriptRoot 'AndroidManifest.xml') -I $platform -R $res -A $assets --auto-add-overlay -o $base
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed: $LASTEXITCODE" }

$sources = @((Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'java') -Filter '*.java' -Recurse).FullName) + @((Get-ChildItem -LiteralPath $gen -Filter '*.java' -Recurse).FullName)
Invoke-JdkTool $jdk javac (@('--release', '8', '-encoding', 'UTF-8', '-Xlint:all', '-Xlint:-options', '-classpath', (J $platform), '-d', (J $classes)) + (J $sources)) 'javac failed'
$cls = (Get-ChildItem -LiteralPath $classes -Filter '*.class' -Recurse).FullName
Invoke-AndroidD8 $jdk $buildTools.FullName (@('--release', '--min-api', '31', '--lib', (J $platform), '--output', (J $dex)) + (J $cls))

$unaligned = Join-Path $out 'unaligned.apk'; $aligned = Join-Path $out 'aligned.apk'; $signed = Join-Path $out "thor-npu-$version.apk"
Copy-Item -LiteralPath $base -Destination $unaligned -Force
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open($unaligned, [IO.Compression.ZipArchiveMode]::Update)
try { [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $dex 'classes.dex'), 'classes.dex') | Out-Null } finally { $zip.Dispose() }
& $zipalign -P 16 -f 4 $unaligned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed: $LASTEXITCODE" }

$keyDir = Join-Path $PSScriptRoot '.signing'; New-Item -ItemType Directory -Force -Path $keyDir | Out-Null
$key = Join-Path $keyDir 'throwaway.keystore'
if (-not (Test-Path -LiteralPath $key)) {
    Invoke-JdkTool $jdk keytool @('-genkeypair', '-keystore', (J $key), '-alias', 'thornpu', '-keyalg', 'RSA', '-keysize', '3072', '-validity', '3650',
        '-storepass', 'android', '-keypass', 'android', '-dname', 'CN=Thor NPU (throwaway key)') 'keytool failed'
}
Invoke-AndroidApkSigner $jdk $buildTools.FullName @('sign', '--ks', (J $key), '--ks-key-alias', 'thornpu', '--ks-pass', 'pass:android',
    '--key-pass', 'pass:android', '--out', (J $signed), (J $aligned))
Invoke-AndroidApkSigner $jdk $buildTools.FullName @('verify', (J $signed))

$perm = (& $aapt2 dump permissions $signed | Out-String)
if ($perm -match 'uses-permission') { throw "the app must request no permission:`n$perm" }
"permissions: none"
(& $aapt2 dump badging $signed | Select-String -Pattern '^(package|minSdkVersion|targetSdkVersion|launchable-activity)') -join "`n"
$z = [IO.Compression.ZipFile]::OpenRead($signed)
try { "assets: " + (($z.Entries | Where-Object FullName -like 'assets/*' | ForEach-Object Name) -join ', ') } finally { $z.Dispose() }
Get-FileHash -LiteralPath $signed -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $signed" }
