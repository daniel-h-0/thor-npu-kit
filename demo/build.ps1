#Requires -Version 7.0
# Builds the app's demo helper for the Thor (arm64, the Android NDK only):
#   .\demo\build.ps1 -Ndk <NDK folder> -Engine <checkout of github.com/daniel-h-0/lsfg-hexagon>
# Like the self-test it uses the Thor's own QNN at run time and links nothing of Qualcomm's.
param([Parameter(Mandatory)][string]$Ndk, [Parameter(Mandatory)][string]$Engine)
$ErrorActionPreference = 'Stop'
$cc = Get-ChildItem "$Ndk\toolchains\llvm\prebuilt\*\bin\clang.exe" | Select-Object -First 1 -ExpandProperty FullName
if (-not $cc) { throw "no clang under $Ndk" }
$repo = Split-Path $PSScriptRoot
$out = Join-Path $PSScriptRoot 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$engineSources = Get-ChildItem -LiteralPath "$Engine\host" -Filter 'lsfg_npu_*.c' | Where-Object Name -ne 'lsfg_npu_pipe.c' | Sort-Object Name | ForEach-Object FullName
if (-not $engineSources) { throw "no engine sources under $Engine\host" }
$sources = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.c' | Sort-Object Name | ForEach-Object FullName
& $cc --target=aarch64-linux-android33 -std=gnu11 -O2 -ffp-contract=off -fPIE -pie -s -Wall -Wextra -Wno-unused-parameter -Wno-unused-function `
    -I "$Engine\host" -I "$repo\selftest" -I $PSScriptRoot -o "$out\thor-npu-demo" @sources @engineSources -lz -lm -ldl
if ($LASTEXITCODE) { throw 'the build failed' }
Get-FileHash "$out\thor-npu-demo" | ForEach-Object { "$($_.Hash.Substring(0,16).ToLower())  $((Get-Item $_.Path).Length) bytes  thor-npu-demo" }
