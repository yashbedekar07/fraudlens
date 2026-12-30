# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Database with SQLAlchemy and Alembic (SQLite, portable to PostgreSQL); decisions, audit log and scores are append-only.
- Import with a report of every bad row; account IDs are replaced by keyed hashes.
- Stored scores and explanations of six models, versioned policies and the review queue.
- Login, role checks in every service function, audit log and log redaction.
- Review workflow with reason codes, escalation, corrections and conflict detection.
- `make seed-demo` and `make seed-demo-real`, and a demo script with screenshots (`docs/demo.md`). `scripts/measure_load_times.py` measures the queue and the case page.
- Streamlit screens for login, review queue and case, started with `make app`.
- Evidence panel with contribution bars, sources and common legitimate reasons, and a comparison of rule, logistic regression and LightGBM with the queue rank of each.
- Assistant with four read-only tools, a filter for every answer and a fixed summary when no AI model runs. `LLM_PROVIDER` is `none` by default; Ollama and Groq are optional.
- Tests that labels, masked fields and Python errors appear on no screen, and that screen code has no SQL and no role checks.
- Ten teach-back questions with answers (`docs/teach_back_1.md`).
- Pages for imports, models and policies, and the audit log, shown by role.
- Returned cases can be reviewed again; five wrong passwords lock a username for 15 minutes, also if it does not exist.
- Online version for Streamlit Community Cloud, prepared but not deployed: synthetic data, no AI model, passwords from the secrets, and a notice that everything is reset at a restart (`docs/deployment.md`).

### Changed
- SQLite instead of PostgreSQL in Docker, a Python service layer instead of FastAPI and JWT, Streamlit's `AppTest` instead of Playwright, no Docker Compose (`docs/proposal.md`).

## [0.1.0] - 2027-01-10

### Added
- Project proposal v1.1 (`docs/proposal.md`) and Word copy.
- `.gitignore`, `.github/CODEOWNERS`.
- Repository skeleton: `src/fraudlens` package, `pyproject.toml`, requirements, `Makefile` and `make.ps1`, smoke test, `data/README.md`.
- Synthetic PaySim fixture generator and Parquet conversion scripts.
- README, PROGRESS and CHANGELOG.
- PaySim download, checksums and EDA report (`docs/eda.md`).
- Temporal split by step (`configs/splits.yaml`, `docs/split.md`).
- Feature registry and leakage-safe builder (`configs/feature_registry.yaml`, `docs/features.md`).
- Leakage tests, including a Hypothesis property test.
- WSL setup steps in the README.
- Rule baseline, logistic regression and LightGBM with explanations for each row (`docs/model_selection.md`).
- `dest_seen_before` feature: destination seen in any earlier step.
- Calibration to a simulated risk estimate, fitted on the calibration period only.
- Evaluation library: PR-AUC, review capacities, expected cost and bootstrap intervals; assumed costs in `configs/costs.yaml`.
- Model registry with SHA-256 check.
- `make evaluate` and the evaluation report (`docs/evaluation_report.md`), including the leakage experiment.
- Local LLM benchmark script and zero-cost budget (`docs/zero_cost_budget.md`). The benchmark has not been run yet.

### Changed
- Rule baseline: the balance rule fires only when about the whole balance moves (99% to 101%); the first version fired on 90% of legitimate TRANSFER and CASH_OUT rows in train.
- The two 24-step destination history features are no longer used by any model, because their coverage fades over time.
- Design: public repository, WSL instead of Docker, Streamlit instead of React (see `docs/proposal.md`).
