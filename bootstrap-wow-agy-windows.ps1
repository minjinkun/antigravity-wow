$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ([Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITECTURE') -ne 'AMD64' -and
    [Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITEW6432') -ne 'AMD64') {
    throw 'The reviewed WOW Windows runtime supports Windows x64 only.'
}

function Find-Python {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $resolved = (& $launcher.Source -3 -c 'import sys; print(sys.executable)').Trim()
            if (Test-Path -LiteralPath $resolved -PathType Leaf) { return $resolved }
        } catch {}
    }
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $candidates = Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*\python.exe') `
        -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
    if ($candidates) { return $candidates[0].FullName }
    return ''
}

$python = Find-Python
if (-not $python) {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw 'Python 3.10+ and winget are unavailable. Install Python and retry.'
    }
    & $winget.Source install -e --id Python.Python.3.12 --scope user `
        --accept-package-agreements --accept-source-agreements --silent
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 installation failed.' }
    $python = Find-Python
    if (-not $python) { throw 'Python was installed but not found. Open a new PowerShell and retry.' }
}

$agy = Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe'
if (-not (Test-Path -LiteralPath $agy -PathType Leaf)) {
    $officialInstaller = Join-Path $env:TEMP ('antigravity-cli-install-' + [guid]::NewGuid() + '.ps1')
    try {
        Invoke-WebRequest 'https://antigravity.google/cli/install.ps1' -OutFile $officialInstaller
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $officialInstaller
        if ($LASTEXITCODE -ne 0) { throw 'Official Antigravity CLI installation failed.' }
    } finally {
        Remove-Item -LiteralPath $officialInstaller -Force -ErrorAction SilentlyContinue
    }
}
if (-not (Test-Path -LiteralPath $agy -PathType Leaf)) {
    throw "Official agy.exe was not found: $agy"
}

$base = Join-Path $env:LOCALAPPDATA 'AntigravityWOW'
$source = Join-Path $base 'source'
$state = Join-Path $base 'state'
$temporary = Join-Path $env:TEMP ('antigravity-wow-' + [guid]::NewGuid())
$archive = Join-Path $temporary 'source.zip'
$expanded = Join-Path $temporary 'expanded'
$revision = 'v0.9.1'
try {
    New-Item -ItemType Directory -Path $temporary -Force | Out-Null
    Invoke-WebRequest "https://github.com/minjinkun/antigravity-wow/archive/refs/tags/$revision.zip" -OutFile $archive
    Expand-Archive -LiteralPath $archive -DestinationPath $expanded -Force
    $archiveRoot = Get-ChildItem -LiteralPath $expanded -Directory | Select-Object -First 1
    if (-not $archiveRoot) { throw 'The downloaded WOW source archive is invalid.' }
    New-Item -ItemType Directory -Path $source -Force | Out-Null
    Copy-Item -Path (Join-Path $archiveRoot.FullName '*') -Destination $source -Recurse -Force
    & (Join-Path $source 'install-wow-agy-windows.ps1') -Action install `
        -Python $python -Agy $agy -StateRoot $state
    if ($LASTEXITCODE -ne 0) { throw 'WOW Windows installation failed.' }
} finally {
    Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction SilentlyContinue
}
