param(
    [string]$QgisRoot = 'C:\Program Files\QGIS 3.44.4'
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonQgis = Join-Path $QgisRoot 'bin\python-qgis.bat'

if (-not (Test-Path $PythonQgis)) {
    Write-Error "python-qgis.bat not found at: $PythonQgis"
    exit 1
}

Push-Location $RepoRoot
try {
    & $PythonQgis -m unittest discover -s tests -t . -v
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
