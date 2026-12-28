param([switch]$BuildHelper)
$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot/../service"
try {
    if (!(Test-Path ".venv/Scripts/python.exe")) {
        python -m venv .venv
        if ($LASTEXITCODE) { throw "Install Python 3.11+ first" }
    }
    $python = ".venv/Scripts/python.exe"
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw "Dependency install failed" }
    if (!(Test-Path config.toml)) { Copy-Item config.example.toml config.toml }
    & $python -m unittest discover -s tests -v
    if ($LASTEXITCODE) { throw "Service checks failed" }
    if ($BuildHelper) { & "$PSScriptRoot/../helper/build.ps1" }
} finally { Pop-Location }
