<#
.SYNOPSIS
  Download PaySim (Kaggle ealaxi/paysim1) into data/raw and write or verify data/checksums.sha256.

.DESCRIPTION
  Windows counterpart of data/download.sh. Used by `.\make.ps1 data`.

  First run:  downloads and unzips, then writes data/checksums.sha256 (commit that file).
  Later runs: skips the download if the CSV is already there (use -Force to download again) and
              fails if a file no longer matches data/checksums.sha256.

  Needs a Kaggle API token in %USERPROFILE%\.kaggle\kaggle.json (or access_token). The token is
  never copied into the repository. Raw data in data/raw is git-ignored and never committed.
#>
param([switch]$Force)

$ErrorActionPreference = "Stop"
$Dataset = "ealaxi/paysim1"
$Root = Split-Path -Parent $PSScriptRoot
$RawDir = "data/raw"
$Checksums = "data/checksums.sha256"
$Py = Join-Path $Root ".venv\Scripts\python.exe"
Set-Location $Root

$kaggleDir = Join-Path $HOME ".kaggle"
$hasToken = (Test-Path (Join-Path $kaggleDir "kaggle.json")) -or (Test-Path (Join-Path $kaggleDir "access_token")) `
    -or $env:KAGGLE_API_TOKEN -or ($env:KAGGLE_USERNAME -and $env:KAGGLE_KEY)
if (-not $hasToken) {
    Write-Host @"
ERROR: no Kaggle API token found in $kaggleDir

To create one:
  1. Sign in at https://www.kaggle.com and open Settings > API Tokens.
  2. Click "Create Legacy API Key". This downloads kaggle.json.
  3. Move it out of Downloads:
       New-Item -ItemType Directory -Force "`$HOME\.kaggle"; Move-Item "`$HOME\Downloads\kaggle.json" "`$HOME\.kaggle\kaggle.json"
  4. Run again: .\make.ps1 data

Never put kaggle.json inside this repository.
"@
    exit 1
}
if (-not (Test-Path $Py)) { Write-Host "ERROR: .venv not found. Run .\make.ps1 setup first."; exit 1 }

New-Item -ItemType Directory -Force $RawDir | Out-Null
$csvs = @(Get-ChildItem -Path $RawDir -Filter *.csv -File)
if ($Force -or $csvs.Count -eq 0) {
    Write-Host "Downloading $Dataset into $RawDir ..."
    # Same as `kaggle datasets download -d ealaxi/paysim1 -p data/raw --unzip`, run through Python
    # because Windows Device Guard blocks pip's kaggle.exe launcher on some machines.
    & $Py -c "import sys; from kaggle.cli import main; sys.argv[0] = 'kaggle'; sys.exit(main())" `
        datasets download -d $Dataset -p $RawDir --unzip
    if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: Kaggle download failed (exit $LASTEXITCODE)."; exit 1 }
    $csvs = @(Get-ChildItem -Path $RawDir -Filter *.csv -File)
} else {
    Write-Host "Found $($csvs.Name -join ', '); skipping download (use -Force to download again)."
}
if ($csvs.Count -eq 0) { Write-Host "ERROR: no CSV in $RawDir after download."; exit 1 }

function Get-Sha256([string]$Path) { (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLowerInvariant() }

if (Test-Path $Checksums) {
    Write-Host "Verifying against $Checksums ..."
    $failed = 0
    foreach ($line in Get-Content $Checksums) {
        if (-not $line.Trim()) { continue }
        $expected, $file = $line -split '\s+\*?', 2
        if (-not (Test-Path $file)) { Write-Host "${file}: MISSING"; $failed++; continue }
        if ((Get-Sha256 $file) -eq $expected) { Write-Host "${file}: OK" } else { Write-Host "${file}: FAILED"; $failed++ }
    }
    if ($failed) { Write-Host "ERROR: $failed file(s) do not match $Checksums."; exit 1 }
} else {
    # Same format as `sha256sum`: "<hash>  <path>", LF line endings.
    $lines = $csvs | Sort-Object Name | ForEach-Object { "$(Get-Sha256 $_.FullName)  $RawDir/$($_.Name)" }
    [System.IO.File]::WriteAllText((Join-Path $Root $Checksums), (($lines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Wrote $Checksums (commit this file):"
    Get-Content $Checksums
}
