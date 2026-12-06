param(
    [string]$ProfileName = ''
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SourceDir = (Resolve-Path (Join-Path $RepoRoot 'aigis')).Path
$ProfilesRoot = Join-Path $env:APPDATA 'QGIS\QGIS3\profiles'

if ([string]::IsNullOrWhiteSpace($ProfileName)) {
    $ProfilesIni = Join-Path $ProfilesRoot 'profiles.ini'
    if (Test-Path $ProfilesIni) {
        $iniContent = Get-Content $ProfilesIni
        $lastLine = $iniContent | Where-Object { $_ -match '^lastProfile\s*=' } | Select-Object -First 1
        $defaultLine = $iniContent | Where-Object { $_ -match '^defaultProfile\s*=' } | Select-Object -First 1
        if ($lastLine) {
            $ProfileName = ($lastLine -split '=', 2)[1].Trim()
        } elseif ($defaultLine) {
            $ProfileName = ($defaultLine -split '=', 2)[1].Trim()
        }
    }
    if ([string]::IsNullOrWhiteSpace($ProfileName)) {
        $ProfileName = 'default'
    }
}

$PluginsDir = Join-Path $ProfilesRoot "$ProfileName\python\plugins"
$TargetDir = Join-Path $PluginsDir 'aigis'

if (-not (Test-Path $PluginsDir)) {
    New-Item -ItemType Directory -Path $PluginsDir -Force | Out-Null
}

if (Test-Path $TargetDir) {
    $item = Get-Item $TargetDir -Force
    $isReparse = ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
    if ($isReparse) {
        $resolvedTarget = $item.Target | Select-Object -First 1
        if ($resolvedTarget -and ((Resolve-Path $resolvedTarget).Path.TrimEnd('\') -eq $SourceDir.TrimEnd('\'))) {
            Write-Output "Already deployed: $TargetDir -> $SourceDir"
            exit 0
        }
    }
    Write-Error "Target already exists and is not a junction to $SourceDir : $TargetDir"
    exit 1
}

New-Item -ItemType Junction -Path $TargetDir -Target $SourceDir | Out-Null
Write-Output "Deployed junction: $TargetDir -> $SourceDir"
