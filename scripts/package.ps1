$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginDir = Join-Path $RepoRoot 'aigis'
$MetadataPath = Join-Path $PluginDir 'metadata.txt'
$DistDir = Join-Path $RepoRoot 'dist'

$versionLine = Get-Content $MetadataPath | Where-Object { $_ -match '^version\s*=' } | Select-Object -First 1
if (-not $versionLine) {
    Write-Error "Version not found in $MetadataPath"
    exit 1
}
$version = ($versionLine -split '=', 2)[1].Trim()

if (-not (Test-Path $DistDir)) {
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
}

$zipPath = Join-Path $DistDir "aigis-$version.zip"
if (Test-Path $zipPath) {
    Remove-Item $zipPath -Force
}

$stagingRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("aigis_pkg_" + [System.Guid]::NewGuid().ToString('N'))
$stagingPlugin = Join-Path $stagingRoot 'aigis'

try {
    New-Item -ItemType Directory -Path $stagingPlugin -Force | Out-Null
    Copy-Item -Path (Join-Path $PluginDir '*') -Destination $stagingPlugin -Recurse -Force

    # Bundle user documentation & multilingual guides inside aigis/
    foreach ($docFile in @('README.md', 'LICENSE')) {
        $src = Join-Path $RepoRoot $docFile
        if (Test-Path $src) {
            Copy-Item -Path $src -Destination (Join-Path $stagingPlugin $docFile) -Force
        }
    }
    $stagingDocs = Join-Path $stagingPlugin 'docs'
    New-Item -ItemType Directory -Path $stagingDocs -Force | Out-Null
    foreach ($guideDoc in @('USER_GUIDE.md', 'TROUBLESHOOTING.md')) {
        $src = Join-Path $RepoRoot "docs\$guideDoc"
        if (Test-Path $src) {
            Copy-Item -Path $src -Destination (Join-Path $stagingDocs $guideDoc) -Force
        }
    }
    $guidesSrc = Join-Path $RepoRoot 'docs\guides'
    if (Test-Path $guidesSrc) {
        Copy-Item -Path $guidesSrc -Destination (Join-Path $stagingDocs 'guides') -Recurse -Force
    }

    Get-ChildItem -Path $stagingPlugin -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
    Get-ChildItem -Path $stagingPlugin -Recurse -File -Filter '*.pyc' | Remove-Item -Force

    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
        $rootPrefix = $stagingRoot.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
        Get-ChildItem -Path $stagingPlugin -Recurse -File | ForEach-Object {
            $relPath = $_.FullName.Substring($rootPrefix.Length).Replace('\', '/')
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $zip,
                $_.FullName,
                $relPath,
                [System.IO.Compression.CompressionLevel]::Optimal
            ) | Out-Null
        }
    }
    finally {
        $zip.Dispose()
    }
    Write-Output "Packaged: $zipPath"
}
finally {
    if (Test-Path $stagingRoot) {
        Remove-Item $stagingRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
