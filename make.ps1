# FraudLens developer commands for Windows (same targets as the Makefile).
# Usage: .\make.ps1 setup | test | lint | data | split | fixture
param([ValidateSet("help", "setup", "test", "lint", "data", "split", "fixture")][string]$Target = "help")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Target) {
    "help" {
        "setup    - create .venv and install requirements-dev.txt"
        "test     - run pytest (synthetic fixture only)"
        "lint     - ruff check + ruff format --check (same as CI)"
        "data     - download PaySim from Kaggle, verify checksums, write data/processed/paysim.parquet"
        "split    - split data/processed/paysim.parquet by step into train/calibration/test/later (configs/splits.yaml)"
        "fixture  - regenerate tests/fixtures/paysim_fixture.csv (no Kaggle needed)"
    }
    "setup" {
        Invoke-Step "python" @("-m", "venv", ".venv")
        Invoke-Step $Py @("-m", "pip", "install", "--upgrade", "pip")
        Invoke-Step $Py @("-m", "pip", "install", "-r", "requirements-dev.txt")
    }
    "test" { Invoke-Step $Py @("-m", "pytest") }
    "lint" {
        Invoke-Step $Py @("-m", "ruff", "check", ".")
        Invoke-Step $Py @("-m", "ruff", "format", "--check", ".")
    }
    "data" {
        Invoke-Step "powershell" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "scripts\download_data.ps1"))
        Invoke-Step $Py @("scripts/convert_parquet.py")
    }
    "split" { Invoke-Step $Py @("-m", "fraudlens.data.split") }
    "fixture" { Invoke-Step $Py @("scripts/make_fixture.py") }
}
