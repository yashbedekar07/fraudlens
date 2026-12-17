# Data

FraudLens uses the **PaySim** synthetic mobile-money dataset. **Raw data is never committed to this repository.**

## Where to get it

| Item | Value |
|---|---|
| Dataset | Synthetic Financial Datasets For Fraud Detection (PaySim), Edgar Lopez-Rojas |
| Kaggle ID | `ealaxi/paysim1` |
| URL | https://www.kaggle.com/datasets/ealaxi/paysim1 |
| Citation | E. A. Lopez-Rojas, A. Elmir and S. Axelsson, "PaySim: A financial mobile money simulator for fraud detection", EMSS 2016 |

You need a free Kaggle account. The download script, the checksums and the Parquet conversion arrive in plan step P1.1.

## Licence

On 15 Dec 2026 the Kaggle dataset page listed the licence as **CC BY-SA 4.0** (Creative Commons Attribution-ShareAlike 4.0). We cite the source and do not redistribute the data.

## Raw data is never committed

- Committing the CSV or a sample of it would redistribute the dataset under its ShareAlike terms.
- The CSV is about 470 MB.
- Tests and CI use a seeded **synthetic** fixture (`scripts/make_fixture.py`), never PaySim rows.

`data/raw/` and `data/processed/` are git-ignored. Keep your Kaggle token in `~/.kaggle/` and never inside the repository.
