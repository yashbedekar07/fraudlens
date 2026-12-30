# FraudLens: Explainable Fraud Investigation Workbench

> **Simulated system: synthetic PaySim data, no real people.** Every score FraudLens shows is a *simulated risk estimate*, not an allegation. No real financial action is ever taken.

FraudLens is a case-investigation workbench for small fraud-operations teams. It trains leakage-safe risk models (a rule baseline and two machine-learning models) on the synthetic PaySim dataset and ranks transactions into a review queue. For each case it shows the features, their contributions and where each value came from. A local LLM assistant can summarise *why* a case was flagged, using only that evidence. Human decisions and reason codes are recorded in an auditable history. The whole stack is free: open-source libraries and a local Ollama model. See [docs/proposal.md](docs/proposal.md) for the full proposal.

## Intended users

| User | What they do in FraudLens |
|---|---|
| **Fraud investigator** | Works the risk-ranked queue, reads the evidence for each case, asks the assistant, records a decision with a reason code, escalates |
| **Supervisor** | Sets review capacity and thresholds, sees the effect on alerts, precision, recall and cost, reviews escalations |

## Status

**Phase 3B: screens** is built: login, review queue, case page, evidence panel, model comparison, assistant, imports and audit log. v0.2 is not released yet ([release notes](docs/release_notes/v0.2.md)). The assistant has not been tried with a real language model yet. **Phase 3A: backend** is complete: database, import, scoring, login and roles, decisions and demo data. **Phase 2: baseline, models and evaluation** is complete except for the local LLM benchmark, which still has to be run on the three laptops ([docs/zero_cost_budget.md](docs/zero_cost_budget.md)). The results are in the [evaluation report](docs/evaluation_report.md), the reasons for each choice in [docs/model_selection.md](docs/model_selection.md). Phase 1 covered data access, EDA, temporal split ([docs/split.md](docs/split.md)), feature registry and leakage tests ([docs/features.md](docs/features.md)). Progress is logged weekly in [PROGRESS.md](PROGRESS.md) and changes in [CHANGELOG.md](CHANGELOG.md).

## Quickstart (Windows)

Needs Python 3.11+.

```powershell
.\make.ps1 setup   # create .venv and install requirements-dev.txt
.\make.ps1 test    # run pytest
.\make.ps1 lint    # run ruff
```

On macOS/Linux use `make setup`, `make test` and `make lint`.

## Setup with WSL (recommended on Windows for the data steps)

Windows can block the pyarrow and DuckDB DLLs, and then Parquet files cannot be read or written. WSL avoids this without changing any Windows security setting. Run Python in Ubuntu and keep using git from Windows.

1. In PowerShell, check that Ubuntu runs on WSL version 2:

   ```powershell
   wsl -l -v
   ```

2. In Ubuntu, create the virtual environment in your Linux home folder (once). Quote the path, because it may contain spaces:

   ```bash
   sudo apt update && sudo apt install -y python3-venv make libgomp1   # libgomp1 is needed by LightGBM
   cd "/mnt/d/path to/fraudlens"
   python3 -m venv ~/.venvs/fraudlens
   source ~/.venvs/fraudlens/bin/activate
   python -m pip install -r requirements-dev.txt
   python -c "import pyarrow.parquet; print('Parquet OK')"
   ```

3. In each new Ubuntu terminal, `cd` to the repo, activate the environment and pass `PY=python` to make:

   ```bash
   source ~/.venvs/fraudlens/bin/activate
   make test PY=python
   make lint PY=python
   make split PY=python    # needs data/processed/paysim.parquet, see data/README.md
   ```

## Reproduce the evaluation

With the PaySim data in place ([data/README.md](data/README.md)), one command trains all models, scores the test period and writes [docs/evaluation_report.md](docs/evaluation_report.md). In Ubuntu:

```bash
make evaluate
```

From PowerShell, using the same WSL environment:

```powershell
.\make.ps1 evaluate
```

The trained models go to `artifacts/registry/`, which git ignores.

The PaySim data is not in the repository; see [data/README.md](data/README.md).

## Demo data

In Ubuntu:

```bash
make seed-demo
```

From PowerShell: `.\make.ps1 seed-demo`. This needs no PaySim data. It creates `.env` with a random key, a database with five demo users, small **demo models** trained on synthetic data, and a synthetic batch with cases to review. The demo models only make the app usable; their scores say nothing about the real models. The passwords are random and are in `demo_users.txt`, which git ignores.

If a database already exists, nothing is changed. `make seed-demo RESET=1` (or `.\make.ps1 seed-demo -Reset`) starts again and renames the old database.

With PaySim and the models from `make evaluate`, `make seed-demo-real` loads one day of the real later period instead.

## Start the app

After `make seed-demo`, in Ubuntu:

```bash
make app
```

From PowerShell: `.\make.ps1 app`. Open http://localhost:8501 and log in with a user from `demo_users.txt`. Ctrl+C stops the app. It only answers on your own computer. Reloading the browser page logs you out; saved decisions stay. Restart the app after `make seed-demo RESET=1`. A guided tour is in [docs/demo.md](docs/demo.md).

![Evidence of one case: bars with the contribution of each signal, a table with sources, and common legitimate reasons. Synthetic data](docs/figures/app/case-evidence.jpg)

### Online demo (not deployed yet)

The app can also start on Streamlit Community Cloud with synthetic data, demo models and no AI model. All decisions are reset when it restarts. The steps are in [docs/deployment.md](docs/deployment.md).

### Assistant (optional)

The case page has an assistant that explains the saved evidence. By default no language model is used: it shows a fixed summary, and everything else works the same. Settings are in `.env` (see [.env.example](.env.example)):

| `LLM_PROVIDER` | Meaning |
|---|---|
| `none` (default) | Always the fixed summary |
| `ollama` | A model on your own computer. Nothing leaves it. Install steps: [docs/zero_cost_budget.md](docs/zero_cost_budget.md) |
| `groq` | Groq's free plan. **The evidence of the case is sent to Groq**, without accounts, names or notes. Synthetic data only |

Every answer passes a filter before it is shown: no accusations, no advice on what to decide, no numbers or features that are not in the evidence. The filter checks words and numbers, not meaning, so an answer can still be wrong.

## Database

The app uses SQLite through SQLAlchemy, so there is no database server to install. The file is `~/.local/share/fraudlens/fraudlens.db` in your WSL home folder, outside the repository. **Do not move it to `/mnt/c` or `/mnt/d`:** we measured large inserts 10 to 30 times slower there, and opening and reading about 200 times slower. To use another place, set `FRAUDLENS_DATABASE_URL` in `.env` (see [.env.example](.env.example)).

Decisions, the audit log and all scores are append-only: database triggers reject every change or deletion.

## Repository layout

```
src/fraudlens/   Python package: data, features, models, eval, db, ingest, scoring, services, ui, demo, llm
configs/         split, feature registry, frozen model choices, costs
scripts/         data conversion, model selection, evaluation, demo data, LLM benchmark
tests/           pytest suite (CI uses synthetic data only)
data/            download instructions; raw data is git-ignored
docs/            proposal and project documents
notebooks/       EDA and experiments
```

## Team

| Member | Role |
|---|---|
| Yash Bedekar | ML and data lead |
| Pankaj Kumawat | Backend and platform lead |
| Abhinav Tirumala | Product, frontend and LLM lead |

Course PW26 DSC02 DL_GenAI_90, group project 4.

---

*Educational project on synthetic data. Nothing here should be used to make decisions about real people.*
