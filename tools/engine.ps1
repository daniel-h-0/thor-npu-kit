# SPDX-License-Identifier: GPL-3.0-or-later
# Shared inputs for the local build and CI. Only prepare_engine.ps1 downloads them.
$EngineRevision = 'd6e28e43ddacc2d0dcfa675f2ec8d534f4fbde26'
$DspRelease = 'v0.1.0'
$DspSHA256 = '3c8bbbba9f7b45f1ff5fc7bca86ac357f147e01666c40c478062b329b76d5162'
$Deps = Join-Path $PSScriptRoot '..\.deps'
$Engine = Join-Path $Deps 'lsfg-hexagon'
$Dsp = Join-Path $Deps 'libthorflow_skel.so'

function Confirm-Engine {
    if (!(Test-Path "$Engine\.git") -or !(Test-Path $Dsp)) { throw 'Run tools/prepare_engine.ps1 first.' }
    $rev = git -C $Engine rev-parse HEAD
    if ($LASTEXITCODE -or $rev -ne $EngineRevision) { throw "Expected lsfg-hexagon $EngineRevision" }
    $dirty = git -C $Engine status --porcelain --ignored --untracked-files=all -- host
    if ($LASTEXITCODE -or $dirty) { throw 'Engine host files changed. Use a clean checkout.' }
    if ((Get-FileHash $Dsp -Algorithm SHA256).Hash -ne $DspSHA256) { throw 'DSP library checksum mismatch.' }
}
