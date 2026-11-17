# Windows PowerShell 5.1 contract/smoke test for AC-only tunnel sleep guard.
$ErrorActionPreference = 'Stop'
$guardScript = (Resolve-Path (Join-Path $PSScriptRoot '..\keep-awake.ps1')).Path
$launcher = (Resolve-Path (Join-Path $PSScriptRoot '..\start-wsl.ps1')).Path

foreach ($path in @($guardScript, $launcher)) {
    $tokens = $null
    $errors = $null
    [System.Management.Automation.Language.Parser]::ParseFile(
        $path, [ref]$tokens, [ref]$errors) | Out-Null
    if ($errors.Count -gt 0) {
        throw "PowerShell syntax error in $path : $($errors[0])"
    }
}

Add-Type -AssemblyName System.Windows.Forms
$onAc = [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus -eq [System.Windows.Forms.PowerLineStatus]::Online
$statusPath = Join-Path $env:TEMP ("dev-shell-awake-test-$PID.status")
$exe = (Get-Process -Id $PID).Path
$arguments = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
               '-File', "`"$guardScript`"", '-ParentProcessId', [string]$PID,
               '-StatusFile', "`"$statusPath`"")
$guard = $null
try {
    $guard = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru -WindowStyle Hidden
    $status = ''
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-Path -LiteralPath $statusPath) {
            $status = Get-Content -LiteralPath $statusPath -Raw
            if ($status -match "^PID=$($guard.Id); Holding=(True|False); AC=(True|False);") { break }
            if ($status -match 'ERROR=') { break }
        }
        $guard.Refresh()
        if ($guard.HasExited) { break }
        Start-Sleep -Milliseconds 200
    }
    if ($status -notmatch "^PID=$($guard.Id); Holding=(True|False); AC=(True|False);") {
        throw "Guard did not initialize: $status"
    }
    $holding = $Matches[1] -eq 'True'
    $reportedAc = $Matches[2] -eq 'True'
    if ($holding -ne $onAc -or $reportedAc -ne $onAc) {
        throw "Unexpected guard state (AC=$onAc, status=$status)"
    }
    Write-Host 'AC-only Windows sleep guard smoke test passed'
} finally {
    if ($guard) {
        $guard.Refresh()
        if (-not $guard.HasExited) { $guard.Kill() }
        $guard.Dispose()
    }
    Remove-Item -LiteralPath $statusPath -ErrorAction SilentlyContinue
}

# Verify launch/stop wiring with a fake WSL command and dummy credentials.
$testDir = Join-Path $env:TEMP ("dev-shell-awake-launcher-$PID")
$global:MockWslInvoked = $false
function global:wsl.exe {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $global:MockWslInvoked = $true
    $global:LASTEXITCODE = 0
}
try {
    [void](New-Item -ItemType Directory -Force -Path $testDir)
    Copy-Item -LiteralPath $guardScript -Destination (Join-Path $testDir 'keep-awake.ps1')
    Copy-Item -LiteralPath $launcher -Destination (Join-Path $testDir 'start-wsl.ps1')
    Set-Content -LiteralPath (Join-Path $testDir 'wslc.env') -Value @(
        'CONTROL_PLANE_TUNNEL_ID=dummy-test-id',
        'CONTROL_PLANE_API_KEY=dummy-test-key'
    )
    & (Join-Path $testDir 'start-wsl.ps1') | Out-Null
    if (-not $global:MockWslInvoked) { throw 'Launcher did not call the WSL command' }

    $launcherStatus = Join-Path $env:TEMP ("dev-shell-wsl-awake-$PID.status")
    if (-not (Test-Path -LiteralPath $launcherStatus)) { throw 'Launcher never started the guard' }
    $data = Get-Content -LiteralPath $launcherStatus -Raw
    if ($data -notmatch '^PID=(\d+); Holding=(True|False); AC=(True|False);') {
        throw "Launcher guard failed: $data"
    }
    $childPid = [int]$Matches[1]
    $recordedAc = $Matches[3] -eq 'True'
    if ($recordedAc -ne $onAc) { throw 'Launcher guard reported wrong power state' }
    Start-Sleep -Milliseconds 300
    if (Get-Process -Id $childPid -ErrorAction SilentlyContinue) {
        throw 'Launcher did not stop the guard after tunnel exit'
    }
    Write-Host 'WSL launcher sleep-guard lifecycle test passed'
} finally {
    Remove-Item Function:global:wsl.exe -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $env:TEMP ("dev-shell-wsl-awake-$PID.status")) -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $testDir -Recurse -Force -ErrorAction SilentlyContinue
}
