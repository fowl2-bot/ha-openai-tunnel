# Attach to native WSL agent tmux sessions from a Windows terminal.
[CmdletBinding()]
param(
    [string]$Session = '',
    [string]$Distribution = '',
    [switch]$Writable,
    [switch]$List,
    [switch]$All
)
$ErrorActionPreference = 'Stop'
if ($All -and ($Session -or $List)) {
    throw '-All cannot be combined with -Session or -List.'
}
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'WSL is unavailable.'
}
$scriptFile = Join-Path $PSScriptRoot 'watch-wsl.sh'
if (-not (Test-Path -PathType Leaf $scriptFile)) {
    throw "Missing $scriptFile"
}
$wslArgs = @()
if ($Distribution) { $wslArgs += @('--distribution', $Distribution) }

# Convert the Windows file path once, then pass only filenames and arguments.
$wslPath = & wsl.exe @wslArgs --exec wslpath -u $scriptFile
if ($LASTEXITCODE -ne 0 -or -not $wslPath) {
    throw "Unable to translate watcher path for WSL: $scriptFile"
}
$wslPath = ([string]($wslPath | Select-Object -First 1)).Trim()

if (-not $Session -or $List -or $All) {
    $sessions = @(& wsl.exe @wslArgs --exec bash $wslPath '--list')
    if ($LASTEXITCODE -ne 0) { throw 'Could not list WSL tmux sessions.' }
    $sessions = @($sessions | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($sessions.Count -eq 0) { throw 'No WSL tmux sessions found.' }

    Write-Host 'Available tmux sessions:'
    for ($i = 0; $i -lt $sessions.Count; $i++) {
        Write-Host ("  {0}) {1}" -f ($i + 1), $sessions[$i])
    }
    if ($List) { return }
    if (-not $All) {
        Write-Host '  0) All sessions (live dashboard)'
    }
    while (-not $All) {
        $selection = Read-Host 'Session number (q to quit)'
        if ($selection -eq 'q') { return }
        if ($selection -eq '0') { $All = $true; break }
        $index = 0
        if ([int]::TryParse($selection, [ref]$index) -and
            $index -ge 1 -and $index -le $sessions.Count) {
            $Session = $sessions[$index - 1]
            break
        }
        if ($null -eq $selection) {
            throw 'No selection. Pass -Session <name> to skip the menu.'
        }
        Write-Host 'Invalid selection.'
    }
    if ($All) {
        if ($Writable) {
            Write-Warning 'tmuxwatch is interactive, so -Writable does not change its permissions.'
        }
        Write-Host 'Opening tmuxwatch here (q to return). Its shortcuts can send input or kill sessions.'
        & wsl.exe @wslArgs --exec bash $wslPath '--dashboard'
        if ($LASTEXITCODE -ne 0) { throw "WSL dashboard exited with code $LASTEXITCODE" }
        return
    }

}
$mode = $(if ($Writable) { 'writable' } else { 'readonly' })
if ($Writable) {
    Write-Warning 'Writable mode permits editing the same terminal as the MCP agent.'
}
& wsl.exe @wslArgs --exec bash $wslPath $Session $mode
if ($LASTEXITCODE -ne 0) { throw "WSL tmux watcher exited with code $LASTEXITCODE" }
