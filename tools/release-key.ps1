# SPDX-License-Identifier: GPL-3.0-or-later
#Requires -Version 7.0
<#
.SYNOPSIS
Makes the kit's release signing key, once, in a folder outside every repository. keytool asks for the password, and you type it.

.DESCRIPTION
The password belongs to the maintainer. This script never asks for it, takes it, stores it or prints it. keytool asks for it
twice when it makes the key, and once more when it exports the public certificate. That third time checks that you can type it
again.

It writes two files into -Folder:
  <alias>.p12        the key: PKCS12, RSA 4096, valid for 10,000 days. It is private. Back it up, and never commit or share it.
  <alias>.cert.pem   its public certificate. Anyone may see it: its SHA-256 identifies the kit's signed APKs.

It refuses to run if -Folder is inside a git work tree, if either file already exists, or if it has no console where you can type
the password unseen. On Windows it limits the key file to you, SYSTEM and Administrators. -DryRun checks all of this and shows the
keytool commands without running them or creating anything.

.EXAMPLE
pwsh -NoProfile -File tools/release-key.ps1 -Folder D:\keys\thor-npu-kit -DryRun
#>
param(
    [Parameter(Mandatory)] [string]$Folder,
    [string]$Alias = 'thornpukit',
    [string]$Name = 'Thor NPU Kit',
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

if ($Alias -notmatch '^[a-z0-9_-]{1,32}$') { throw "Alias: lower-case letters, digits, '_' and '-' only (1 to 32)." }
if ($Name -notmatch '^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$') { throw "Name: letters, digits, spaces, '.', '_' and '-' only. It is readable in every signed APK." }

$full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Folder)
for ($d = $full; $d; $d = Split-Path -Parent $d) {
    if (Test-Path -LiteralPath (Join-Path $d '.git')) { throw "$full is inside the git work tree at $d. Pick a folder outside every repository." }
}
$ks = Join-Path $full "$Alias.p12"
$pem = Join-Path $full "$Alias.cert.pem"
foreach ($f in $ks, $pem) { if (Test-Path -LiteralPath $f) { throw "$f already exists. This script never replaces a key. Move it away first, if you mean to." } }
if ($full -match 'OneDrive|Dropbox|Google Drive|iCloud') { Write-Warning "$full looks like a cloud-synced folder. The key is safer in a local folder, with backups you make on purpose." }
if (-not $DryRun -and ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected)) {
    throw 'Run this in a console window, with nothing piped or redirected: keytool asks for the password there and does not echo it.'
}

# keytool: a Windows JDK, else the JDK in WSL (as the build uses), else keytool on PATH off Windows.
$wsl = $false
if ($IsWindows) {
    . (Join-Path $PSScriptRoot 'android.ps1')
    if ($full -notmatch '^[A-Za-z]:\\') { throw 'Pick a folder on a local drive (a drive letter). Copy the key to the network afterwards, as a backup.' }
    try { $jdk = Resolve-HostJdk } catch { if ($DryRun) { Write-Warning "No JDK found: $_"; $jdk = $null } else { throw } }
    $wsl = $jdk -eq 'WSL'
    if ($wsl) {
        $mount = '/mnt/' + $full.Substring(0, 1).ToLowerInvariant()
        wsl.exe --exec test -d $mount
        if ($LASTEXITCODE) { throw "WSL cannot see drive $($full.Substring(0, 2)) ($mount). Pick a folder on a drive WSL mounts, such as C:." }
        $keytool = 'keytool'
        function P([string]$p) { ConvertTo-JdkPath 'WSL' $p }
    } else {
        $keytool = if ($jdk) { Join-Path $jdk 'keytool.exe' } else { 'keytool.exe' }
        function P([string]$p) { $p }
    }
} else {
    $found = Get-Command keytool -ErrorAction SilentlyContinue
    if (-not $found -and -not $DryRun) { throw 'Install a JDK: keytool is not on PATH.' }
    $keytool = if ($found) { $found.Source } else { 'keytool' }
    function P([string]$p) { $p }
}

$make = @('-genkeypair', '-keystore', (P $ks), '-storetype', 'PKCS12', '-alias', $Alias, '-keyalg', 'RSA', '-keysize', '4096',
          '-validity', '10000', '-dname', "CN=$Name")
$export = @('-exportcert', '-rfc', '-keystore', (P $ks), '-storetype', 'PKCS12', '-alias', $Alias, '-file', (P $pem))
$show = @('-printcert', '-file', (P $pem))
$runner = if ($wsl) { "wsl.exe --exec $keytool" } else { $keytool }
function Show([string[]]$a) { '  ' + $runner + ' ' + (($a | ForEach-Object { if ($_ -match ' ') { "'$_'" } else { $_ } }) -join ' ') }

if ($DryRun) {
    "Dry run: nothing made. Checks passed for $full."
    "It would run, and keytool would ask for the password itself:"
    Show $make
    Show $export
    Show $show
    if ($IsWindows) { "and limit $ks to you, SYSTEM and Administrators." }
    return
}

function Invoke-Keytool([string[]]$a) { if ($wsl) { wsl.exe --exec $keytool @a } else { & $keytool @a } }

New-Item -ItemType Directory -Force -Path $full | Out-Null
"Making the key. keytool asks for a new password (at least 6 characters), then for it again."
Invoke-Keytool $make
if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $ks)) { throw "keytool did not make the key ($LASTEXITCODE). Nothing to clean up unless $ks exists." }

if ($IsWindows) {
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    icacls.exe $ks /inheritance:r /grant:r "*${me}:F" '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE) { Write-Warning "Could not limit who can read $ks (icacls $LASTEXITCODE; a FAT or exFAT drive has no permissions). Keep the folder private." }
}

"Exporting the public certificate. keytool asks for the password once more: type the one you just chose."
for ($try = 1; $try -le 3; $try++) {
    Invoke-Keytool $export
    if (-not $LASTEXITCODE -and (Test-Path -LiteralPath $pem)) { break }
    if ($try -lt 3) { Write-Warning 'That did not open the key. Try again.' }
}
if (-not (Test-Path -LiteralPath $pem)) {
    throw ("The key was made, but three tries did not open it again, so the password typed now is not the one typed when it was made. " +
           "A key nobody can open is no use: delete $ks and run this again.")
}

Invoke-Keytool $show
@"

Made: $ks (private) and $pem (public).
Back it up now, before anything is signed with it:
  1. Put the password in your password manager.
  2. Copy $(Split-Path -Leaf $ks) to two places away from this PC, for example an encrypted USB drive kept at home and an encrypted
     archive in storage you trust. Keep it out of every repository and every unencrypted cloud folder.
  3. From each copy, run: keytool -list -keystore <copy> -storetype PKCS12. It asks the password and shows the key: that proves both.
  4. Keep $(Split-Path -Leaf $pem) and the SHA-256 above where you keep the project's notes: they are public.
Without the key and its password no update can install over an APK signed with it, and users would have to uninstall (losing the
app's data) to change keys.
"@
