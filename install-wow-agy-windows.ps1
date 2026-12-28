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
    throw '현재 WOW Windows 런타임은 Windows x64만 검증했습니다.'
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
    throw 'Python 3.10+가 필요합니다. winget install -e --id Python.Python.3.12 --scope user'
}
$version = (& $Python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")').Trim()
$parts = $version.Split('.')
if ([int]$parts[0] -lt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -lt 10)) {
    throw "Python 3.10+가 필요합니다. 현재 버전: $version"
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
    throw '공식 Antigravity CLI가 필요합니다: irm https://antigravity.google/cli/install.ps1 | iex'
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
& $Python @arguments
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($Action -eq 'install') {
    Write-Host '설치 완료. 새 PowerShell 또는 CMD에서 wow-agy를 실행하세요.'
    Write-Host '내부 영속 목표: /gogo 완료 조건이 명확한 목표'
}
