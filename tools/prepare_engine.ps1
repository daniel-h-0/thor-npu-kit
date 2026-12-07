#Requires -Version 7.0
# SPDX-License-Identifier: GPL-3.0-or-later
# Explicit network step. Never reset an existing checkout or replace a local library.
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\engine.ps1"
New-Item -ItemType Directory -Force -Path $Deps | Out-Null
$url = 'https://github.com/daniel-h-0/lsfg-hexagon'
if (!(Test-Path $Engine)) {
    git clone -c core.autocrlf=false --no-checkout "$url.git" $Engine
    if ($LASTEXITCODE) { throw 'Cannot clone lsfg-hexagon' }
    git -C $Engine checkout --detach $EngineRevision
    if ($LASTEXITCODE) { throw 'Cannot check out the pinned engine' }
}
if (!(Test-Path $Dsp)) {
    $temp = Join-Path $Deps ([IO.Path]::GetRandomFileName())
    try {
        Invoke-WebRequest "$url/releases/download/$DspRelease/libthorflow_skel.so" -OutFile $temp
        if ((Get-FileHash $temp -Algorithm SHA256).Hash -ne $DspSHA256) { throw 'DSP library checksum mismatch.' }
        Move-Item -LiteralPath $temp -Destination $Dsp
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
    }
}
Confirm-Engine
"Verified lsfg-hexagon $EngineRevision and $DspRelease DSP $DspSHA256"
