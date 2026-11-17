# Windows PowerShell 5.1-compatible contract tests with a mocked wsl.exe.
$ErrorActionPreference = 'Stop'
$watch = (Resolve-Path (Join-Path $PSScriptRoot '..\watch-wsl.ps1')).Path
$global:WatcherCalls = @()
$global:WatcherSelection = '2'

function global:wsl.exe {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $global:WatcherCalls += ,@($Arguments)
    $global:LASTEXITCODE = 0
    if ($Arguments -contains 'wslpath') {
        return '/mnt/c/mock/watch-wsl.sh'
    }
    if ($Arguments -contains '--list') {
        return @('carplay', 'verification', 'workspace')
    }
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

    $global:WatcherCalls = @()
    & $watch -Session carplay -Writable -Distribution Ubuntu 3>$null
    Assert-True ($global:WatcherCalls[1] -contains 'writable') 'Writable mode was not forwarded'
    Assert-True ($global:WatcherCalls[1] -contains 'Ubuntu') 'Distribution was not forwarded'

    Write-Host 'Windows PowerShell watcher contract tests passed'
} finally {
    Remove-Item Function:global:wsl.exe -ErrorAction SilentlyContinue
    Remove-Item Function:global:Read-Host -ErrorAction SilentlyContinue
}
