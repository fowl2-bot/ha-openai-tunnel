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
        Write-Host '  0) All sessions (split view)'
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
        if (-not (Get-Command wt.exe -ErrorAction SilentlyContinue)) {
            throw 'Windows Terminal (wt.exe) is required for All sessions.'
        }
        $mode = $(if ($Writable) { 'writable' } else { 'readonly' })
        if ($Writable) {
            Write-Warning 'Writable mode permits editing the same terminals as the MCP agents.'
        }

        # Windows Terminal accepts multiple actions delimited by literal ';'.
        # Split the largest pane first, alternating orientation by depth,
        # rather than shrinking the newest pane repeatedly.
        $terminalArgs = @('-w', '-1')
        $leaves = New-Object System.Collections.ArrayList
        for ($i = 0; $i -lt $sessions.Count; $i++) {
            if ($i -eq 0) {
                $terminalArgs += @('new-tab', '--title', $sessions[$i],
                                   '--suppressApplicationTitle')
                [void]$leaves.Add(@{Depth = 0})
            } else {
                $target = 0
                for ($j = 1; $j -lt $leaves.Count; $j++) {
                    if ($leaves[$j].Depth -lt $leaves[$target].Depth) { $target = $j }
                }
                $depth = $leaves[$target].Depth
                $direction = $(if (($depth % 2) -eq 0) { '-V' } else { '-H' })
                $terminalArgs += @(';', 'move-focus', 'first')
                for ($j = 0; $j -lt $target; $j++) {
                    $terminalArgs += @(';', 'move-focus', 'nextInOrder')
                }
                $terminalArgs += @(';', 'split-pane', $direction, '--size', '0.5',
                                   '--title', $sessions[$i], '--suppressApplicationTitle')
                $leaves[$target].Depth = $depth + 1
                $leaves.Insert($target + 1, @{Depth = $depth + 1})
            }
            $terminalArgs += @('wsl.exe') + $wslArgs +
                             @('--exec', 'bash', $wslPath, $sessions[$i], $mode)
        }

        Write-Host ("Opening {0} {1} tmux views in Windows Terminal." -f $sessions.Count, $mode)
        & wt.exe @terminalArgs
        if ($LASTEXITCODE -ne 0) { throw "Windows Terminal exited with code $LASTEXITCODE" }
        return
    }

}
$mode = $(if ($Writable) { 'writable' } else { 'readonly' })
if ($Writable) {
    Write-Warning 'Writable mode permits editing the same terminal as the MCP agent.'
}
& wsl.exe @wslArgs --exec bash $wslPath $Session $mode
if ($LASTEXITCODE -ne 0) { throw "WSL tmux watcher exited with code $LASTEXITCODE" }
