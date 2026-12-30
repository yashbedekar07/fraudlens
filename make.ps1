# FraudLens developer commands for Windows (same targets as the Makefile).
# Usage: .\make.ps1 setup | test | lint | data | split | evaluate | fixture | seed-demo | seed-demo-real [-Reset] | app
param([ValidateSet("help", "setup", "test", "lint", "data", "split", "evaluate", "fixture", "seed-demo", "seed-demo-real", "app")][string]$Target = "help", [switch]$Reset)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

function Invoke-WslMake([string]$MakeTarget) {
    # Runs in WSL, because Windows can block the Parquet DLL. WSL starts in the current folder.
    # Other distribution: $env:FRAUDLENS_WSL_DISTRO = "Ubuntu-24.04"
    $Distro = if ($env:FRAUDLENS_WSL_DISTRO) { $env:FRAUDLENS_WSL_DISTRO } else { "Ubuntu" }
    Invoke-Step "wsl.exe" @("-d", $Distro, "-e", "bash", "-c", "source ~/.venvs/fraudlens/bin/activate && make $MakeTarget")
}

switch ($Target) {
    "help" {
        "setup    - create .venv and install requirements-dev.txt"
        "test     - run pytest (synthetic fixture only)"
        "lint     - ruff check + ruff format --check (same as CI)"
        "data     - download PaySim from Kaggle, verify checksums, write data/processed/paysim.parquet"
        "split    - split data/processed/paysim.parquet by step into train/calibration/test/later (configs/splits.yaml)"
        "evaluate - train, calibrate and test the frozen models in WSL, write docs/evaluation_report.md"
        "fixture  - regenerate tests/fixtures/paysim_fixture.csv (no Kaggle needed)"
        "seed-demo      - demo database with synthetic data and demo models, in WSL (-Reset to start again)"
        "seed-demo-real - the same with one day of real later-period rows; needs PaySim and evaluate"
        "app            - start the app on http://localhost:8501, in WSL (after seed-demo; Ctrl+C stops it)"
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
    "evaluate" { Invoke-WslMake "evaluate" }
    "seed-demo" { Invoke-WslMake $(if ($Reset) { "seed-demo RESET=1" } else { "seed-demo" }) }
    "seed-demo-real" { Invoke-WslMake $(if ($Reset) { "seed-demo-real RESET=1" } else { "seed-demo-real" }) }
    "app" { Invoke-WslMake "app" }
    "fixture" { Invoke-Step $Py @("scripts/make_fixture.py") }
}
