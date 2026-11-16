# Launch a native-WSL tmux MCP server + outbound stdio tunnel, using wslc.env without
# putting the token in the command line or on the Linux filesystem.
[CmdletBinding()]
param(
    [string]$Distribution = ''
)
$ErrorActionPreference = 'Stop'
$envFile = Join-Path $PSScriptRoot 'wslc.env'
$scriptFile = Join-Path $PSScriptRoot 'start-wsl.sh'
$compatFile = Join-Path $PSScriptRoot 'mcp-legacy-stdio.py'
$names = @('CONTROL_PLANE_TUNNEL_ID', 'CONTROL_PLANE_API_KEY', 'LOG_LEVEL', 'LOG_FORMAT')
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'WSL not found. Install and configure a WSL2 Linux distro first.'
}
if (-not (Test-Path -PathType Leaf $envFile)) {
    throw "No $envFile. Configure wslc.env first."
}

$settings = @{}
foreach ($line in [System.IO.File]::ReadAllLines($envFile)) {
    $clean = $line.Trim()
    if (-not $clean -or $clean.StartsWith('#')) { continue }
    if ($clean -notmatch '^([A-Z][A-Z0-9_]*)=(.*)$') {
        throw 'Invalid entry in wslc.env (expected KEY=value).'
    }
    $key = $Matches[1]
    $value = $Matches[2]
    if ($names -notcontains $key) { throw "Unexpected variable in wslc.env: $key" }
    $settings[$key] = $value
}
foreach ($required in @('CONTROL_PLANE_TUNNEL_ID', 'CONTROL_PLANE_API_KEY')) {
    if (-not $settings.ContainsKey($required) -or -not $settings[$required].Trim() -or $settings[$required] -like 'replace-with-*') {
        throw "Missing $required in wslc.env."
    }
}

# WSLENV /u: Windows -> WSL only; /p translates the script path to /mnt/... .
# Restore inherited Windows variables when the WSL process exits.
$forward = @($names | Where-Object { $settings.ContainsKey($_) } | ForEach-Object { "$_/u" })
$forward += 'DEV_SHELL_WSL_SCRIPT/pu'
$forward += 'DEV_SHELL_WSL_COMPAT_SCRIPT/pu'
$saved = @{}
foreach ($key in @($names) + @('DEV_SHELL_WSL_SCRIPT', 'DEV_SHELL_WSL_COMPAT_SCRIPT', 'WSLENV')) {
    $saved[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}
try {
    foreach ($key in $names) {
        if ($settings.ContainsKey($key)) { [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process') }
    }
    [Environment]::SetEnvironmentVariable('DEV_SHELL_WSL_SCRIPT', $scriptFile, 'Process')
    [Environment]::SetEnvironmentVariable('DEV_SHELL_WSL_COMPAT_SCRIPT', $compatFile, 'Process')
    $add = $forward -join ':'
    $previous = $saved['WSLENV']
    [Environment]::SetEnvironmentVariable('WSLENV', $(if ($previous) { "$($previous):$add" } else { $add }), 'Process')
    Write-Host 'Starting native WSL tmux MCP. No GitHub login required.'
    Write-Warning 'Do not run this and the wslc container simultaneously with the same tunnel ID.'
    $args = @()
    if ($Distribution) { $args += @('--distribution', $Distribution) }
    $args += @('--exec', 'bash', '-c', 'set -o pipefail; sed ''s/\r$//'' "$DEV_SHELL_WSL_SCRIPT" | bash')
    Write-Host 'Please wait: starting WSL and preparing the MCP service...'
    Write-Host 'First launch may install dependencies. Press Ctrl+C to stop once running.'
    & wsl.exe @args
    if ($LASTEXITCODE -ne 0) { throw "Native WSL launcher exited with code $LASTEXITCODE" }
} finally {
    foreach ($key in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process')
    }
}
