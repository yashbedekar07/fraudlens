# FraudLens: Explainable Fraud Investigation Workbench

> **Simulated system: synthetic PaySim data, no real people.** Every score FraudLens shows is a *simulated risk estimate*, not an allegation. No real financial action is ever taken.

FraudLens is a case-investigation workbench for small fraud-operations teams. It trains leakage-safe risk models (a rule baseline and two machine-learning models) on the synthetic PaySim dataset and ranks transactions into a review queue. For each case it shows the features, their contributions and where each value came from. A local LLM assistant can summarise *why* a case was flagged, using only that evidence. Human decisions and reason codes are recorded in an auditable history. The whole stack is free: open-source libraries, a local Ollama model and Docker. See [docs/proposal.md](docs/proposal.md) for the full proposal.

## Intended users

| User | What they do in FraudLens |
|---|---|
| **Fraud investigator** | Works the risk-ranked queue, reads the evidence for each case, asks the assistant, records a decision with a reason code, escalates |
| **Supervisor** | Sets review capacity and thresholds, sees the effect on alerts, precision, recall and cost, reviews escalations |

## Status

**Phase 0: setup** (repository, proposal, skeleton, CI, backlog). Progress is logged weekly in [PROGRESS.md](PROGRESS.md) and changes in [CHANGELOG.md](CHANGELOG.md).

## Quickstart (Windows)

Needs Python 3.11+.

```powershell
.\make.ps1 setup   # create .venv and install requirements-dev.txt
.\make.ps1 test    # run pytest
.\make.ps1 lint    # run ruff
```

On macOS/Linux use `make setup`, `make test` and `make lint`.

The PaySim data is not in the repository; see [data/README.md](data/README.md).

## Repository layout

```
src/fraudlens/   Python package: data, features, models, api, llm
scripts/         data conversion and synthetic fixture generator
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
