# SPDX-License-Identifier: GPL-3.0-or-later
# Shared by the two APK builds. The SDK is on Windows. Java may be on Windows or in WSL.
function Resolve-AndroidSdk {
    $roots = $env:ANDROID_SDK_ROOT, $env:ANDROID_HOME, "$env:USERPROFILE\AppData\Local\Android\Sdk"
    foreach ($root in $roots) {
        if ($root -and (Test-Path -LiteralPath "$root\build-tools")) { return (Resolve-Path -LiteralPath $root).Path }
    }
    throw 'Set ANDROID_HOME to a Windows Android SDK with build tools 35.0.0.'
}

function Resolve-HostJdk {
    $javac = Get-Command javac.exe -ErrorAction SilentlyContinue
    foreach ($bin in @("$env:JAVA_HOME\bin", $(if ($javac) { Split-Path $javac.Source }))) {
        if ($bin -and (Test-Path "$bin\javac.exe") -and (Test-Path "$bin\keytool.exe")) { return $bin }
    }
    wsl.exe --exec javac -version | Out-Null
    if ($LASTEXITCODE) { throw 'Set JAVA_HOME or install a JDK in WSL.' }
    return 'WSL'
}

function ConvertTo-JdkPath($jdk, [string[]]$paths) {
    foreach ($path in $paths) {
        $full = [IO.Path]::GetFullPath($path)
        if ($jdk -ne 'WSL') { $full }
        elseif ($full -match '^([A-Za-z]):\\(.*)$') { '/mnt/' + $Matches[1].ToLowerInvariant() + '/' + $Matches[2].Replace('\','/') }
        else { throw "WSL needs a local drive path: $full" }
    }
}

function Invoke-JdkTool($jdk, $tool, [string[]]$arguments, $failure) {
    if ($jdk -eq 'WSL') { wsl.exe --exec $tool @arguments }
    else { & "$jdk\$tool.exe" @arguments }
    if ($LASTEXITCODE) { throw "$failure ($LASTEXITCODE)" }
}

function Invoke-AndroidD8($jdk, $tools, [string[]]$arguments) {
    $jar = ConvertTo-JdkPath $jdk "$tools\lib\d8.jar"
    Invoke-JdkTool $jdk java (@('-Xmx1024M', '-cp', $jar, 'com.android.tools.r8.D8') + $arguments) 'D8 failed'
}

function Invoke-AndroidApkSigner($jdk, $tools, [string[]]$arguments) {
    $jar = ConvertTo-JdkPath $jdk "$tools\lib\apksigner.jar"
    Invoke-JdkTool $jdk java (@('-jar', $jar) + $arguments) 'apksigner failed'
}
