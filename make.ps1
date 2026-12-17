# FraudLens developer commands for Windows (same targets as the Makefile).
# Usage: .\make.ps1 setup | test | lint
param([ValidateSet("help", "setup", "test", "lint")][string]$Target = "help")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Target) {
    "help" {
        "setup  - create .venv and install requirements-dev.txt"
        "test   - run pytest"
        "lint   - ruff check + ruff format --check (same as CI)"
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
}
