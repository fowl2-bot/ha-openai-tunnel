# Holds a Windows idle-sleep request only on AC power, for the lifetime of
# the calling native WSL tunnel launcher. No administrator privileges needed.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(1, [int]::MaxValue)]
    [int]$ParentProcessId,
    [string]$StatusFile = ''
)
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -Namespace WslTunnelAwake -Name Kernel32 -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint flags);
'@

$ES_CONTINUOUS = [uint32]2147483648
$ES_SYSTEM_REQUIRED = [uint32]1
$parent = Get-Process -Id $ParentProcessId -ErrorAction SilentlyContinue
if (-not $parent) { exit 0 }
$holding = $false
try {
    while ($true) {
        $parent.Refresh()
        if ($parent.HasExited) { break }

        $onAc = [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus -eq [System.Windows.Forms.PowerLineStatus]::Online

        if ($onAc -and -not $holding) {
            $previous = [WslTunnelAwake.Kernel32]::SetThreadExecutionState(
                ($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED))
            if ($previous -eq 0) { throw 'SetThreadExecutionState failed.' }
            $holding = $true
        } elseif (-not $onAc -and $holding) {
            [void][WslTunnelAwake.Kernel32]::SetThreadExecutionState($ES_CONTINUOUS)
            $holding = $false
        }

        if ($StatusFile) {
            "PID=$PID; Holding=$holding; AC=$onAc; Checked=$((Get-Date).ToString('o'))" |
                Set-Content -LiteralPath $StatusFile
        }
        Start-Sleep -Seconds 20
    }
} catch {
    if ($StatusFile) {
        "PID=$PID; ERROR=$($_.Exception.Message)" | Set-Content -LiteralPath $StatusFile
    }
    throw
} finally {
    if ($holding) {
        [void][WslTunnelAwake.Kernel32]::SetThreadExecutionState($ES_CONTINUOUS)
    }
    $parent.Dispose()
}
