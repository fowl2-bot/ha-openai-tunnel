# Windows PowerShell 5.1-compatible contract tests with a mocked wsl.exe.
$ErrorActionPreference = 'Stop'
$watch = (Resolve-Path (Join-Path $PSScriptRoot '..\watch-wsl.ps1')).Path
$global:WatcherCalls = @()
$global:WatcherSelection = '2'
$global:TerminalCalls = @()
$global:WatcherSessions = @('carplay', 'verification', 'workspace')

function global:wsl.exe {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $global:WatcherCalls += ,@($Arguments)
    $global:LASTEXITCODE = 0
    if ($Arguments -contains 'wslpath') {
        return '/mnt/c/mock/watch-wsl.sh'
    }
    if ($Arguments -contains '--list') {
        return $global:WatcherSessions
    }
}

function global:wt.exe {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $global:TerminalCalls += ,@($Arguments)
    $global:LASTEXITCODE = 0
}

function global:Read-Host {
    param([string]$Prompt)
    return $global:WatcherSelection
}

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

try {
    $tokens = $null
    $parseErrors = $null
    [System.Management.Automation.Language.Parser]::ParseFile(
        $watch, [ref]$tokens, [ref]$parseErrors
    ) | Out-Null
    Assert-True ($parseErrors.Count -eq 0) 'PowerShell watcher has a syntax error'

    $global:WatcherCalls = @()
    & $watch -List
    Assert-True ($global:WatcherCalls.Count -eq 2) '-List must resolve path and list sessions'
    Assert-True ($global:WatcherCalls[1] -contains '--list') '-List did not invoke the session listing'
    Assert-True ($global:WatcherCalls[1] -notcontains 'readonly') '-List must not attach'

    $global:WatcherCalls = @()
    & $watch -Session carplay
    Assert-True ($global:WatcherCalls.Count -eq 2) '-Session should bypass listing'
    Assert-True ($global:WatcherCalls[1] -contains 'carplay') '-Session lost the session name'
    Assert-True ($global:WatcherCalls[1] -contains 'readonly') 'Read-only must be the default'

    $global:WatcherCalls = @()
    & $watch
    Assert-True ($global:WatcherCalls.Count -eq 3) 'Picker must list sessions then attach'
    Assert-True ($global:WatcherCalls[2] -contains 'verification') 'Picker did not resolve selection 2'

    $global:WatcherSelection = '0'
    $global:WatcherCalls = @()
    $global:TerminalCalls = @()
    & $watch
    Assert-True ($global:WatcherCalls.Count -eq 3) 'All-session picker should enumerate and invoke dashboard'
    Assert-True ($global:WatcherCalls[2] -contains '--dashboard') 'Picking 0 must launch the in-place dashboard'
    Assert-True ($global:TerminalCalls.Count -eq 0) 'Picker must not launch Windows Terminal'
    $global:WatcherSelection = '2'

    $global:WatcherCalls = @()
    & $watch -Session carplay -Writable -Distribution Ubuntu 3>$null
    Assert-True ($global:WatcherCalls[1] -contains 'writable') 'Writable mode was not forwarded'
    Assert-True ($global:WatcherCalls[1] -contains 'Ubuntu') 'Distribution was not forwarded'

    $global:WatcherCalls = @()
    $global:TerminalCalls = @()
    & $watch -All
    Assert-True ($global:WatcherCalls.Count -eq 3) '-All should resolve path, enumerate, and monitor'
    Assert-True ($global:WatcherCalls[2] -contains '--dashboard') '-All must launch in the current console'
    Assert-True ($global:TerminalCalls.Count -eq 0) '-All must not open Windows Terminal'

    $global:WatcherSessions = @('carplay', 'verification', 'workspace', 'fourth')
    $global:WatcherCalls = @()
    $global:TerminalCalls = @()
    & $watch -All -Distribution Ubuntu
    Assert-True ($global:WatcherCalls.Count -eq 3) 'Four-session view must still have one dashboard'
    Assert-True ($global:WatcherCalls[2] -contains 'Ubuntu') 'Distribution must be forwarded'
    Assert-True ($global:WatcherCalls[2] -contains '--dashboard') 'Four-session view must monitor'

    $global:WatcherCalls = @()
    & $watch -All -Writable 3>$null
    Assert-True ($global:WatcherCalls[2] -contains '--dashboard') 'Writable mode must not bypass the dashboard'
    Assert-True ($global:WatcherCalls[2] -notcontains 'writable') 'Dashboard remains read-only'

    $failed = $false
    try { & $watch -All -Session carplay } catch { $failed = $true }
    Assert-True $failed '-All and -Session should conflict'

    Write-Host 'Windows PowerShell watcher contract tests passed'
} finally {
    Remove-Item Function:global:wt.exe -ErrorAction SilentlyContinue
    Remove-Item Function:global:wsl.exe -ErrorAction SilentlyContinue
    Remove-Item Function:global:Read-Host -ErrorAction SilentlyContinue
}

# The Windows CI job invokes this entry point; cover the native tunnel guard too.
& (Join-Path $PSScriptRoot 'test-keep-awake.ps1')
