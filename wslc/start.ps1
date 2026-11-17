# Windows PowerShell 5.1+; run from any directory. Safe to run repeatedly.
# A Git checkout is updated with --ff-only. Images are built before existing containers stop.
[CmdletBinding()]
param(
    [string]$Image = 'dev-shell-mcp:local',
    [string]$ContainerName = 'dev-shell-mcp',
    [string]$VolumeName = 'dev-shell-mcp-data',
    [switch]$SkipUpdate,
    [switch]$ForceRebuild
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$context = Join-Path $repo 'dev_shell_mcp'
$dockerfile = Join-Path $context 'Dockerfile'
$envFile = Join-Path $PSScriptRoot 'wslc.env'
$stateFile = Join-Path $PSScriptRoot ('.deploy-state-' + $ContainerName + '.json')

function Assert-LastExit([string]$Message) {
    if ($LASTEXITCODE -ne 0) { throw $Message }
}

function Get-Names([string[]]$Lines) {
    # Match a whole column, not a substring (e.g. dev-shell-mcp vs dev-shell-mcp-2).
    return @($Lines | Where-Object { @($_ -split '\s+') -contains $ContainerName }).Count -gt 0
}

if (-not (Get-Command wslc -ErrorAction SilentlyContinue)) {
    throw 'wslc.exe is unavailable. Run wsl --update, then wslc version.'
}
if (-not (Test-Path -PathType Leaf $envFile)) {
    throw "Copy wslc.env.example to wslc.env and supply the tunnel credentials: $envFile"
}
foreach ($key in @('CONTROL_PLANE_TUNNEL_ID', 'CONTROL_PLANE_API_KEY')) {
    $match = Get-Content -Path $envFile | Where-Object { $_ -match "^$key=(.+)$" } | Select-Object -First 1
    if (-not $match -or $match -match 'replace-with-') {
        throw "Configure $key in $envFile"
    }
}

if ((Test-Path (Join-Path $repo '.git')) -and -not $SkipUpdate) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'git is needed to fetch updates. Pass -SkipUpdate to run offline.' }
    Write-Host 'Checking GitHub for updates (fast-forward only)...'
    & git -C $repo pull --ff-only
    Assert-LastExit 'git pull failed; existing container was not changed.'
} elseif (-not (Test-Path (Join-Path $repo '.git')) -and -not $SkipUpdate) {
    Write-Warning 'This folder is not a Git checkout, so updates cannot be fetched. Clone the repository once for automatic updates.'
}

# Fingerprint only the OCI build inputs. Credential changes recreate the container but do not rebuild the image.
$buildHash = @((Get-FileHash -Algorithm SHA256 $dockerfile).Hash, (Get-FileHash -Algorithm SHA256 (Join-Path $context 'start.py')).Hash) -join ':'
$envHash = (Get-FileHash -Algorithm SHA256 $envFile).Hash
$old = $null
if (Test-Path -PathType Leaf $stateFile) {
    try { $old = Get-Content -Raw -Path $stateFile | ConvertFrom-Json }
    catch { Write-Warning 'Deployment state is unreadable; rebuilding safely.' }
}

$all = @(& wslc container list --all)
Assert-LastExit 'Could not list WSL containers; existing container was not changed.'
$exists = Get-Names $all
$running = $false
if ($exists) {
    $active = @(& wslc container list)
    Assert-LastExit 'Could not list running WSL containers; existing container was not changed.'
    $running = Get-Names $active
}

$sameImage = $null -ne $old -and $old.buildHash -eq $buildHash -and $old.image -eq $Image
$sameDeployment = $sameImage -and $old.envHash -eq $envHash -and $old.volume -eq $VolumeName
if ($exists -and $sameDeployment -and -not $ForceRebuild) {
    if ($running) {
        Write-Host "$ContainerName is already running and up to date."
    } else {
        & wslc container start $ContainerName
        Assert-LastExit 'wslc container start failed'
        Write-Host "Started existing up-to-date container $ContainerName."
    }
    return
}

# Build *before* stopping the existing service. On build or pull failure it remains running.
if (-not $sameImage -or $ForceRebuild -or -not $exists) {
    Write-Host 'Building updated Dev Shell MCP image...'
    & wslc build -t $Image -f $dockerfile $context
    Assert-LastExit 'wslc image build failed; existing container was not changed.'
}

$volumes = @(& wslc volume list)
Assert-LastExit 'Could not list volumes; existing container was not changed.'
if (-not (@($volumes | Where-Object { @($_ -split '\s+') -contains $VolumeName }).Count -gt 0)) {
    & wslc volume create $VolumeName
    Assert-LastExit 'wslc volume create failed; existing container was not changed.'
}

if ($exists) {
    if ($running) {
        & wslc container stop $ContainerName
        Assert-LastExit 'wslc container stop failed; old container was not removed.'
    }
    & wslc container remove $ContainerName
    Assert-LastExit 'wslc container remove failed; persistent volume was not removed.'
}
& wslc run -d --name $ContainerName --env-file $envFile -v "${VolumeName}:/data" $Image
Assert-LastExit "wslc run failed; the persistent $VolumeName volume is intact."

# Only mark a deployment successful after the replacement container has started.
$state = @{ image = $Image; volume = $VolumeName; buildHash = $buildHash; envHash = $envHash }
$tmp = "$stateFile.tmp"
$state | ConvertTo-Json | Set-Content -Path $tmp -Encoding UTF8
Move-Item -Path $tmp -Destination $stateFile -Force
Write-Host "Started $ContainerName. Logs: wslc container logs $ContainerName"
