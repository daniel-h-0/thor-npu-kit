#Requires -Version 7.0
# Builds the self-test for the Thor (arm64, the Android NDK only):
#   .\selftest\build.ps1 -Ndk <NDK folder> -Engine <checkout of github.com/daniel-h-0/lsfg-hexagon>
# The NPU's side of the engine (libthorflow_skel.so) is that project's release file; nothing of Qualcomm's is linked or copied.
param([Parameter(Mandatory)][string]$Ndk, [Parameter(Mandatory)][string]$Engine)
$ErrorActionPreference = 'Stop'
$cc = Get-ChildItem "$Ndk\toolchains\llvm\prebuilt\*\bin\clang.exe" | Select-Object -First 1 -ExpandProperty FullName
if (-not $cc) { throw "no clang under $Ndk" }
$out = Join-Path $PSScriptRoot 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$engineSources = Get-ChildItem -LiteralPath "$Engine\host" -Filter 'lsfg_npu_*.c' | Where-Object Name -ne 'lsfg_npu_pipe.c' | Sort-Object Name | ForEach-Object FullName
if (-not $engineSources) { throw "no engine sources under $Engine\host" }
# (-ffp-contract=off: the engine's parameters and this test's scene are defined bit for bit)
& $cc --target=aarch64-linux-android33 -std=gnu11 -O2 -ffp-contract=off -fPIE -pie -s -Wall -Wextra -Wno-unused-parameter -I "$Engine\host" -I $PSScriptRoot `
    -o "$out\thor-npu-test" "$PSScriptRoot\main.c" "$PSScriptRoot\exact.c" "$PSScriptRoot\frame.c" "$PSScriptRoot\tensor_unit.c" @engineSources -lz -lm -ldl
if ($LASTEXITCODE) { throw 'the build failed' }
Get-FileHash "$out\thor-npu-test" | ForEach-Object { "$($_.Hash.Substring(0,16).ToLower())  $((Get-Item $_.Path).Length) bytes  thor-npu-test" }
