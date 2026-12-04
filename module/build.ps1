#Requires -Version 7.0
# Builds module\out\thor_npu.ko and thor_npu_check.ko with the Android NDK's clang alone (no kernel source). The same NDK gives the same bytes.
param([string]$Ndk = '')
$ErrorActionPreference = 'Stop'
if (-not $Ndk) {
    $sdk = @($env:ANDROID_SDK_ROOT, $env:ANDROID_HOME, (Join-Path $env:LOCALAPPDATA 'Android\Sdk')) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
    $Ndk = Get-ChildItem -LiteralPath (Join-Path $sdk 'ndk') -Directory | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1 -ExpandProperty FullName
}
$clang = Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
$out = New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'out')
$flags = '--target=aarch64-linux-gnu', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-builtin', '-fno-pic', '-fno-common', '-mgeneral-regs-only', '-ffixed-x18',
    '-mbranch-protection=bti', '-fno-stack-protector', '-fno-asynchronous-unwind-tables', '-fno-unwind-tables', '-fno-addrsig', '-fno-ident', '-fno-jump-tables'
foreach ($m in @{ name = 'thor_npu'; define = @() }, @{ name = 'thor_npu_check'; define = @('-DCHECK_ONLY') }) {
    $ko = Join-Path $out "$($m.name).ko"
    & $clang @flags @($m.define) -c (Join-Path $PSScriptRoot 'thor_npu.c') -o $ko
    if ($LASTEXITCODE) { throw "$($m.name) was not built" }
    '{0}  {1}  ({2:N0} bytes)' -f (Get-FileHash -LiteralPath $ko).Hash.ToLower(), (Split-Path -Leaf $ko), (Get-Item -LiteralPath $ko).Length
}
