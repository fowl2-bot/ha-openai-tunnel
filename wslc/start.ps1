# Windows PowerShell 5.1+; run from any working directory.
# Builds the same OCI image used by the HAOS app and creates a persistent wslc volume.
[CmdletBinding()]
param(
    [string]$Image = 'dev-shell-mcp:local',
    [string]$ContainerName = 'dev-shell-mcp',
    [string]$VolumeName = 'dev-shell-mcp-data'
)
$ErrorActionPreference = 'Stop'
$context = Join-Path (Split-Path -Parent $PSScriptRoot) 'dev_shell_mcp'
$dockerfile = Join-Path $context 'Dockerfile'
$envFile = Join-Path $PSScriptRoot 'wslc.env'

if (-not (Get-Command wslc -ErrorAction SilentlyContinue)) {
    throw 'wslc.exe is unavailable. Update WSL (wsl --update), then check wslc version.'
}
if (-not (Test-Path -PathType Leaf $envFile)) {
    throw "Copy wslc.env.example to wslc.env and fill in the tunnel credentials: $envFile"
}
$required = @('CONTROL_PLANE_TUNNEL_ID', 'CONTROL_PLANE_API_KEY')
foreach ($key in $required) {
    $match = Get-Content -Path $envFile | Where-Object { $_ -match "^$key=(.+)$" } | Select-Object -First 1
    if (-not $match -or $match -match 'replace-with-') {
        throw "Configure $key in $envFile"
    }
}
& wslc build -t $Image -f $dockerfile $context
if ($LASTEXITCODE -ne 0) { throw 'wslc image build failed' }
& wslc volume create $VolumeName
if ($LASTEXITCODE -ne 0) { throw 'wslc volume create failed' }
& wslc run -d --name $ContainerName --env-file $envFile -v "${VolumeName}:/data" $Image
if ($LASTEXITCODE -ne 0) {
    throw "wslc run failed. If the container already exists, use: wslc container start $ContainerName"
}
Write-Host "Started $ContainerName. Try: wslc container logs $ContainerName"
