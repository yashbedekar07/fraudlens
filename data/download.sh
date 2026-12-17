#!/usr/bin/env bash
# Download the PaySim dataset from Kaggle into data/raw and verify checksums.
#
# First run:  downloads, then writes data/checksums.sha256 (commit that file).
# Later runs: skips the download if the CSV is already present (use --force to
#             re-download) and checks the files against data/checksums.sha256.
#
# Needs the Kaggle CLI (pip install kaggle) and an API token in
# ~/.kaggle/kaggle.json. The token is never copied into this repository.
set -euo pipefail

DATASET="ealaxi/paysim1"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RAW_DIR="data/raw"
CHECKSUMS="data/checksums.sha256"
KAGGLE_JSON="${HOME}/.kaggle/kaggle.json"
FORCE=0
[[ "${1:-}" == "--force" ]] && FORCE=1

cd "$REPO_ROOT"

if [[ ! -f "$KAGGLE_JSON" && ! -f "${HOME}/.kaggle/access_token" && -z "${KAGGLE_API_TOKEN:-}" \
      && ( -z "${KAGGLE_USERNAME:-}" || -z "${KAGGLE_KEY:-}" ) ]]; then
  cat >&2 <<EOF
ERROR: Kaggle API token not found at $KAGGLE_JSON

To create it:
  1. Sign in at https://www.kaggle.com and open Settings > API Tokens
  2. Click "Create Legacy API Key". This downloads kaggle.json.
  3. Move it to $KAGGLE_JSON
       mkdir -p ~/.kaggle && mv ~/Downloads/kaggle.json ~/.kaggle/
       chmod 600 ~/.kaggle/kaggle.json        # macOS/Linux
  4. Re-run: make data

Never put kaggle.json inside this repository.
EOF
  exit 1
fi

if ! command -v kaggle >/dev/null 2>&1; then
  echo "ERROR: kaggle CLI not found. Install the project requirements: pip install -r requirements.txt" >&2
  exit 1
fi

mkdir -p "$RAW_DIR"
shopt -s nullglob
csvs=("$RAW_DIR"/*.csv)
if [[ $FORCE -eq 1 || ${#csvs[@]} -eq 0 ]]; then
  echo "Downloading $DATASET into $RAW_DIR ..."
  kaggle datasets download -d "$DATASET" -p "$RAW_DIR" --unzip
  csvs=("$RAW_DIR"/*.csv)
else
  echo "Found ${csvs[*]}; skipping download (use --force to re-download)."
fi

if [[ ${#csvs[@]} -eq 0 ]]; then
  echo "ERROR: no CSV found in $RAW_DIR after download." >&2
  exit 1
fi

if [[ -f "$CHECKSUMS" ]]; then
  echo "Verifying against $CHECKSUMS ..."
  sha256sum -c "$CHECKSUMS"
else
  echo "No $CHECKSUMS yet; writing it (commit this file)."
  sha256sum "${csvs[@]}" > "$CHECKSUMS"
  cat "$CHECKSUMS"
fi
