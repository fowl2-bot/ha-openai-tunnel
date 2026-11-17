# Attach to native WSL agent tmux sessions from a Windows terminal.
[CmdletBinding()]
param(
    [string]$Session = '',
    [string]$Distribution = '',
    [switch]$Writable,
    [switch]$List
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'WSL is unavailable.'
}

$scriptFile = Join-Path $PSScriptRoot 'watch-wsl.sh'
if (-not (Test-Path -PathType Leaf $scriptFile)) {
    throw "Missing $scriptFile"
}
$wslArgs = @()
if ($Distribution) { $wslArgs += @('--distribution', $Distribution) }

# Pass only a path and simple arguments to WSL. Multiline -c scripts are
# mangled by Windows PowerShell's native-command quoting/CRLF handling.
$wslPath = & wsl.exe @wslArgs --exec wslpath -u $scriptFile
if ($LASTEXITCODE -ne 0 -or -not $wslPath) {
    throw "Unable to translate watcher path for WSL: $scriptFile"
}
$wslPath = ([string]($wslPath | Select-Object -First 1)).Trim()

$mode = $(if ($Writable) { 'writable' } else { 'readonly' })
$action = $(if ($List) { 'list' } else { 'watch' })
if ($Writable -and -not $List) {
    Write-Warning 'Writable mode permits editing the same terminal as the MCP agent.'
}
$target = $(if ($Session) { $Session } else { '--select' })
$wslArgs += @('--exec', 'bash', $wslPath, $target, $mode, $action)
& wsl.exe @wslArgs
if ($LASTEXITCODE -ne 0) { throw "WSL tmux watcher exited with code $LASTEXITCODE" }
