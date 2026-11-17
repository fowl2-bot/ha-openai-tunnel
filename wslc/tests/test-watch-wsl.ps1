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
    Assert-True ($global:WatcherCalls.Count -eq 2) 'All-session picker should only enumerate sessions'
    Assert-True ($global:TerminalCalls.Count -eq 1) 'Picking 0 should open Windows Terminal'
    $pickerArgs = $global:TerminalCalls[0]
    Assert-True (@($pickerArgs | Where-Object { $_ -eq 'split-pane' }).Count -eq 2) 'Picker all-view needs two splits'
    Assert-True (@($pickerArgs | Where-Object { $_ -eq 'readonly' }).Count -eq 3) 'Picker all-view should be read-only'
    $global:WatcherSelection = '2'

    $global:WatcherCalls = @()
    & $watch -Session carplay -Writable -Distribution Ubuntu 3>$null
    Assert-True ($global:WatcherCalls[1] -contains 'writable') 'Writable mode was not forwarded'
    Assert-True ($global:WatcherCalls[1] -contains 'Ubuntu') 'Distribution was not forwarded'

    $global:WatcherCalls = @()
    $global:TerminalCalls = @()
    & $watch -All
    Assert-True ($global:WatcherCalls.Count -eq 2) '-All must resolve path and enumerate sessions'
    Assert-True ($global:TerminalCalls.Count -eq 1) '-All must invoke Windows Terminal once'
    $argsAll = $global:TerminalCalls[0]
    Assert-True ($argsAll[0] -eq '-w' -and $argsAll[1] -eq '-1') '-All must create a new window'
    Assert-True (@($argsAll | Where-Object { $_ -eq 'split-pane' }).Count -eq 2) 'Three sessions require two splits'
    Assert-True (@($argsAll | Where-Object { $_ -eq 'new-tab' }).Count -eq 1) 'All panes should share one tab'
    Assert-True ($argsAll -contains 'move-focus') 'Splits must target a balanced pane'
    foreach ($name in $global:WatcherSessions) {
        Assert-True ($argsAll -contains $name) "Missing named pane: $name"
    }
    Assert-True (@($argsAll | Where-Object { $_ -eq 'readonly' }).Count -eq 3) 'All views should be read-only'

    $global:WatcherSessions = @('carplay', 'verification', 'workspace', 'fourth')
    $global:WatcherCalls = @()
    $global:TerminalCalls = @()
    & $watch -All -Distribution Ubuntu
    $argsAll = $global:TerminalCalls[0]
    Assert-True (@($argsAll | Where-Object { $_ -eq 'split-pane' }).Count -eq 3) 'Four sessions require three splits'
    Assert-True (@($argsAll | Where-Object { $_ -eq 'Ubuntu' }).Count -eq 4) 'Distribution must reach every pane'
    Assert-True (@($argsAll | Where-Object { $_ -eq '-V' }).Count -eq 1) 'Four-pane layout needs one vertical split'
    Assert-True (@($argsAll | Where-Object { $_ -eq '-H' }).Count -eq 2) 'Four-pane layout needs two horizontal splits'

    $global:TerminalCalls = @()
    & $watch -All -Writable 3>$null
    $argsAll = $global:TerminalCalls[0]
    Assert-True (@($argsAll | Where-Object { $_ -eq 'writable' }).Count -eq 4) 'Explicit writable mode must reach every pane'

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
