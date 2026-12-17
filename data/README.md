# Data

FraudLens uses the **PaySim** synthetic mobile-money dataset. **Raw data is never committed to this repository.** Only this README, the download script and `checksums.sha256` are tracked.

## Source

| Item | Value |
|---|---|
| Dataset | Synthetic Financial Datasets For Fraud Detection (PaySim), Edgar Lopez-Rojas |
| Kaggle ID | `ealaxi/paysim1` |
| URL | https://www.kaggle.com/datasets/ealaxi/paysim1 |
| File | `PS_20174392719_1491204439457_log.csv` (178 MB zipped, 471 MB unzipped) |
| Citation | E. A. Lopez-Rojas, A. Elmir and S. Axelsson, "PaySim: A financial mobile money simulator for fraud detection", 28th European Modeling and Simulation Symposium (EMSS), Larnaca, Cyprus, 2016 |

## Licence

The Kaggle dataset page lists the licence as **CC BY-SA 4.0** (Creative Commons Attribution-ShareAlike 4.0 International, https://creativecommons.org/licenses/by-sa/4.0/). **Checked 2026-12-17** (first read 2026-12-15).

- **Attribution:** we cite the dataset and the paper above wherever we report results from it.
- **ShareAlike:** redistributing the data or anything derived from it would have to be under CC BY-SA 4.0. We avoid that by not redistributing it at all.
- The test fixture `tests/fixtures/paysim_fixture.csv` is **not** derived from PaySim rows. `scripts/make_fixture.py` generates it from a random seed; only the column layout matches.

## Size (measured 2026-12-17)

| | Value |
|---|---|
| Rows | **6,362,620** |
| Fraud (`isFraud = 1`) | **8,213** (0.1291%) |
| Flagged by the simulator rule (`isFlaggedFraud = 1`) | 16 |
| `step` range | 1–743 (1 step = 1 hour of simulated time) |
| `data/processed/paysim.parquet` | 200 MB (zstd) |

## Columns

| Column | Type in Parquet | Meaning |
|---|---|---|
| `step` | int32 | Hour of the simulation |
| `type` | string | `CASH_IN`, `CASH_OUT`, `DEBIT`, `PAYMENT`, `TRANSFER` |
| `amount` | float64 | Transaction amount in local currency |
| `nameOrig` | string | Origin account ID |
| `oldbalanceOrg` | float64 | Origin balance before the transaction |
| `newbalanceOrig` | float64 | Origin balance after the transaction (post-event) |
| `nameDest` | string | Destination account ID (`M…` = merchant, `C…` = customer) |
| `oldbalanceDest` | float64 | Destination balance before (no information for merchants) |
| `newbalanceDest` | float64 | Destination balance after (post-event; no information for merchants) |
| `isFraud` | int8 | Label: transaction made by a fraudulent agent in the simulation |
| `isFlaggedFraud` | int8 | Simulator's rule: transfers above 200,000 |

The post-event balances and `isFraud` must never reach a model (see the feature availability registry, plan step P1.4).

## How to download

You need a free Kaggle account and an API token.

1. **Create the token (once).** Sign in at https://www.kaggle.com, open *Settings > API Tokens* and click *Create Legacy API Key*. Move the downloaded `kaggle.json` to `~/.kaggle/kaggle.json` (Windows: `%USERPROFILE%\.kaggle\kaggle.json`). On macOS/Linux run `chmod 600 ~/.kaggle/kaggle.json`. **Never put this file inside the repository.** `.gitignore` excludes `kaggle.json` as a safety net.
2. **Install the dependencies:** `.\make.ps1 setup` (Windows) or `make setup`.
3. **Download, verify and convert:**

   ```powershell
   .\make.ps1 data      # Windows
   ```
   ```bash
   make data            # macOS/Linux
   ```

   - `scripts/download_data.ps1` (Windows) or `data/download.sh` runs `kaggle datasets download -d ealaxi/paysim1 -p data/raw --unzip`. If the CSV is already there, the download is skipped (`-Force` / `--force` downloads again).
   - The first run wrote `data/checksums.sha256`, which is committed. Every later run checks the CSV against it and fails if the file has changed.
   - `scripts/convert_parquet.py` reads the CSV with explicit column types (pyarrow by default; `--engine duckdb` if DuckDB works on your machine) and writes `data/processed/paysim.parquet`. It prints the row and fraud counts.

Tests and CI never need Kaggle: they use only the synthetic fixture (`.\make.ps1 fixture` regenerates it).

## Why raw data is not committed

- **Licence:** committing the CSV, or a sample of it, would redistribute the dataset and bring its ShareAlike terms into the repository. Downloading it from the source keeps the attribution and the terms with Kaggle.
- **Size:** 471 MB is far beyond what belongs in git.
- **Practice:** the project treats account IDs as sensitive (proposal §2), so real-looking transaction rows stay out of version control.
- **Reproducibility without copying:** the committed `checksums.sha256` proves everyone uses the same file.

`data/raw/` and `data/processed/` are git-ignored.
