param(
    [ValidateSet('install', 'status', 'restore')]
    [string]$Action = 'install',
    [string]$Python = '',
    [string]$Agy = '',
    [string]$StateRoot = ''
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = $PSScriptRoot

if ([Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITECTURE') -ne 'AMD64' -and
    [Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITEW6432') -ne 'AMD64') {
    throw 'The reviewed WOW Windows runtime supports Windows x64 only.'
}

if (-not $Python) {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $Python = (& $launcher.Source -3 -c 'import sys; print(sys.executable)').Trim()
    } else {
        $command = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($command) { $Python = $command.Source }
    }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Python 3.10+ is required: winget install -e --id Python.Python.3.12 --scope user'
}
$versionText = (& $Python --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $versionText -notmatch '^Python\s+(\d+)\.(\d+)') {
    throw "Unable to read the selected Python version: $Python"
}
$major = [int]$Matches[1]
$minor = [int]$Matches[2]
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 10)) {
    throw "Python 3.10+ is required. Current version: $versionText"
}

if (-not $Agy) {
    $defaultAgy = Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe'
    if (Test-Path -LiteralPath $defaultAgy -PathType Leaf) {
        $Agy = $defaultAgy
    } else {
        $command = Get-Command agy.exe -ErrorAction SilentlyContinue
        if ($command) { $Agy = $command.Source }
    }
}
if (-not $Agy -or -not (Test-Path -LiteralPath $Agy -PathType Leaf)) {
    throw 'Official Antigravity CLI is required: irm https://antigravity.google/cli/install.ps1 | iex'
}
if (-not $StateRoot) {
    $StateRoot = Join-Path $env:LOCALAPPDATA 'AntigravityWOW\state'
}

$arguments = @(
    (Join-Path $root 'windows_install.py'), $Action,
    '--agy', $Agy,
    '--python', $Python,
    '--home', $env:USERPROFILE,
    '--local-app-data', $env:LOCALAPPDATA,
    '--state-root', $StateRoot
)
$output = (& $Python @arguments 2>&1 | Out-String)
if ($output) { Write-Output $output.TrimEnd() }
if ($LASTEXITCODE -ne 0) {
    if ($env:GITHUB_ACTIONS -eq 'true') {
        $message = $output.Replace('%', '%25').Replace("`r", '%0D').Replace("`n", '%0A')
        Write-Output "::error file=install-wow-agy-windows.ps1,title=Windows installer failed::$message"
    }
    throw "windows_install.py failed with exit code $LASTEXITCODE"
}

if ($Action -eq 'install') {
    Write-Host 'Installation complete. Open a new PowerShell or CMD and run wow-agy.'
    Write-Host 'Persistent internal goal: /gogo <objective>'
}
