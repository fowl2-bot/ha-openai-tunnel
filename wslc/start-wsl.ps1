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
$awakeFile = Join-Path $PSScriptRoot 'keep-awake.ps1'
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
$awakeProcess = $null
try {
    # Keep Windows awake during this tunnel session, but only while on AC.
    # The child also checks this launcher's PID so abrupt termination cannot
    # leave a permanent sleep inhibitor behind.
    $awakeStatus = Join-Path $env:TEMP ("dev-shell-wsl-awake-$PID.status")
    try {
        Remove-Item -LiteralPath $awakeStatus -ErrorAction SilentlyContinue
        $awakeArgs = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                       '-File', "`"$awakeFile`"", '-ParentProcessId', [string]$PID,
                       '-StatusFile', "`"$awakeStatus`"")
        $awakeProcess = Start-Process -FilePath (Get-Process -Id $PID).Path -ArgumentList $awakeArgs -WindowStyle Hidden -PassThru
        $ready = $false
        for ($attempt = 0; $attempt -lt 15; $attempt++) {
            if (Test-Path -LiteralPath $awakeStatus) {
                $status = Get-Content -LiteralPath $awakeStatus -Raw
                if ($status -match "^PID=$($awakeProcess.Id); Holding=(True|False); AC=(True|False);") {
                    $ready = $true
                    break
                }
                if ($status -match 'ERROR=') { break }
            }
            $awakeProcess.Refresh()
            if ($awakeProcess.HasExited) { break }
            Start-Sleep -Milliseconds 200
        }
        if ($ready) {
            Write-Host 'Windows idle sleep inhibited while on AC and the tunnel is running.'
        } else {
            Write-Warning 'Windows AC-only sleep guard did not initialize.'
        }
    } catch {
        Write-Warning "Windows AC-only sleep guard unavailable: $($_.Exception.Message)"
    }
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
    if ($awakeProcess) {
        try {
            $awakeProcess.Refresh()
            if (-not $awakeProcess.HasExited) { $awakeProcess.Kill() }
        } catch {
            Write-Warning "Could not stop Windows sleep guard: $($_.Exception.Message)"
        } finally {
            $awakeProcess.Dispose()
        }
    }
    foreach ($key in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process')
    }
}
