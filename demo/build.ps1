#Requires -Version 7.0
# Builds the app's demo helper for the Thor (arm64, the Android NDK only):
#   .\demo\build.ps1 -Ndk <NDK folder> -Engine <checkout of github.com/daniel-h-0/lsfg-hexagon> [-Qairt <QAIRT 2.52 SDK folder>]
# It links nothing of Qualcomm's: the upscaler loads QNN at run time from the runtime the app carries. With -Qairt, the kit's own declarations
# of QNN's interface are first checked against that SDK's headers (tests/qnn_abi_check.c and tests/qnn_htp_check.c; compile time only).
param([Parameter(Mandatory)][string]$Ndk, [Parameter(Mandatory)][string]$Engine, [string]$Qairt = '')
$ErrorActionPreference = 'Stop'
$cc = Get-ChildItem "$Ndk\toolchains\llvm\prebuilt\*\bin\clang.exe" | Select-Object -First 1 -ExpandProperty FullName
if (-not $cc) { throw "no clang under $Ndk" }
$repo = Split-Path $PSScriptRoot
if ($Qairt) {
    $inc = Join-Path (Resolve-Path -LiteralPath $Qairt).Path 'include\QNN'
    if (-not (Test-Path -LiteralPath (Join-Path $inc 'QnnInterface.h'))) { throw "no QNN headers under $Qairt" }
    foreach ($check in 'qnn_abi_check.c', 'qnn_htp_check.c') {
        & $cc --target=aarch64-linux-android33 -std=gnu11 -fsyntax-only -Wall -I $inc -I "$repo\selftest" -I $PSScriptRoot (Join-Path $repo "tests\$check")
        if ($LASTEXITCODE) { throw "the kit's QNN declarations differ from the SDK's headers ($check)" }
    }
    "QNN layouts: the same as the SDK's headers"
}
$out = Join-Path $PSScriptRoot 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$engineSources = Get-ChildItem -LiteralPath "$Engine\host" -Filter 'lsfg_npu_*.c' | Where-Object Name -ne 'lsfg_npu_pipe.c' | Sort-Object Name | ForEach-Object FullName
if (-not $engineSources) { throw "no engine sources under $Engine\host" }
$sources = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.c' | Sort-Object Name | ForEach-Object FullName
& $cc --target=aarch64-linux-android33 -std=gnu11 -O2 -ffp-contract=off -fPIE -pie -s -Wall -Wextra -Wno-unused-parameter -Wno-unused-function `
    -I "$Engine\host" -I "$repo\selftest" -I $PSScriptRoot -o "$out\thor-npu-demo" @sources @engineSources -lz -lm -ldl
if ($LASTEXITCODE) { throw 'the build failed' }
Get-FileHash "$out\thor-npu-demo" | ForEach-Object { "$($_.Hash.Substring(0,16).ToLower())  $((Get-Item $_.Path).Length) bytes  thor-npu-demo" }
