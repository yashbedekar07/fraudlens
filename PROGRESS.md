# FraudLens progress log

One dated entry per week (and per working day where useful). Old entries are never rewritten. Every entry states the spend, which must stay $0 (zero-cost rule, proposal §7.2).

## 2026-12-17

### Completed
- P0.2 Proposal v1.1 committed first ([`4993735`](https://github.com/yashbedekar07/fraudlens/commit/4993735)) plus Word copy in `docs/` ([`a2e636b`](https://github.com/yashbedekar07/fraudlens/commit/a2e636b)); `.gitignore` extended for venv, secrets, data and Parquet ([`aea064b`](https://github.com/yashbedekar07/fraudlens/commit/aea064b)) — Yash
- P0.1 CODEOWNERS (`* @yashbedekar07`) ([`9a28970`](https://github.com/yashbedekar07/fraudlens/commit/9a28970)); `main` protected (PR + 1 approval + Code Owner review, no force push or deletion); collaborators invited — Yash
- P0.3 Repo skeleton: `src/fraudlens` package, pyproject, requirements, Makefile + `make.ps1`, smoke test, `data/README.md` (PaySim, CC BY-SA 4.0) ([PR #1](https://github.com/yashbedekar07/fraudlens/pull/1)) — Yash

### Experiments & results
- Tests green locally on Windows: 5 passed, 7 fixture tests skipped until P1.1; ruff clean.

### Design changes
- None.

### Obstacles & fixes
- Windows Smart App Control blocks DuckDB's DLL, so data steps that need DuckDB run in Docker or CI.

### Next week
- P0.4 CI and pre-commit, P0.5 backlog, then Phase 1 (P1.1 data access and licence).

### Spend: $0

## 2026-12-17 (afternoon)

### Completed
- P0.6 README v0 (simulated-system banner, users, quickstart, team), PROGRESS.md and CHANGELOG.md ([PR #2](https://github.com/yashbedekar07/fraudlens/pull/2)) — Yash
- P0.4 CI: GitHub Actions on Python 3.11 (ruff check, ruff format --check, pytest on synthetic data); pre-commit with ruff and detect-secrets, baseline with 0 findings ([PR #3](https://github.com/yashbedekar07/fraudlens/pull/3)) — Yash
- P0.5 Backlog: `docs/project_plan.md`, `docs/BACKLOG.md`, and `scripts/github/create_backlog.ps1`, which created 14 labels, milestones v0.1/v0.2/v1.0 and issues [#4](https://github.com/yashbedekar07/fraudlens/issues/4)–[#18](https://github.com/yashbedekar07/fraudlens/issues/18) (P1.1–P2.10) with acceptance criteria ([PR #19](https://github.com/yashbedekar07/fraudlens/pull/19)) — Yash

### Experiments & results
- CI green on PR #19 and on `main` (lint and test, Python 3.11).

### Design changes
- `make lint` / `.\make.ps1 lint` now run the same checks as CI (ruff check + ruff format --check).

### Obstacles & fixes
- Windows Device Guard blocks the `.exe` launchers pip installs (pre-commit, detect-secrets), so those tools run as `python -m ...` locally and CI enforces the checks.

### Next week
- Phase 1: P1.1 data access and licence (#4), then P1.2 EDA (#5).

### Spend: $0

## 2026-12-17 (P1.1)

### Completed
- P1.1 Data access and licence ([#4](https://github.com/yashbedekar07/fraudlens/issues/4), [PR #21](https://github.com/yashbedekar07/fraudlens/pull/21)): Kaggle download scripts (Windows + bash) with SHA-256 checksums, CSV → Parquet (pyarrow, DuckDB optional), `make.ps1 data` / `make data`, synthetic fixture committed, `data/README.md` with licence (CC BY-SA 4.0, checked 2026-12-17) — Yash

### Experiments & results
- PaySim: 6,362,620 rows, 8,213 fraud (0.1291%), 16 `isFlaggedFraud`, steps 1–743; Parquet 200 MB, conversion 4.6 s on a laptop.
- Tests: 13 passed, 0 skipped (fixture tests now active); CI green on PR #21, including the "no PaySim data downloaded" check.

### Design changes
- Parquet engine switched to pyarrow by default; DuckDB optional (`--engine duckdb`).

### Obstacles & fixes
- Smart App Control blocks DuckDB and pip's `kaggle.exe`, so the Kaggle CLI runs through Python and pyarrow does the conversion.
- kaggle 2.2.5 misses its `six` dependency; added to requirements.

### Next week
- P1.2 EDA (#5), paired with Abhinav.

### Spend: $0

## 2026-12-18 (P1.2)

### Completed
- P1.2 EDA ([#5](https://github.com/yashbedekar07/fraudlens/issues/5), [PR #23](https://github.com/yashbedekar07/fraudlens/pull/23)): `scripts/eda_report.py` → `docs/eda.md` + 5 figures in `docs/figures/eda/`, `notebooks/01_eda.ipynb` (outputs cleared), leakage table for P1.4, fixture-only tests — Yash (pair: Abhinav; review: Pankaj)

### Experiments & results
- Fraud only in TRANSFER (4,097) and CASH_OUT (4,116); none to merchant accounts.
- Proposal split: train 0.077% fraud, calibration 0.39% (1,084 frauds), test 0.53% (1,052) — both above the 300-fraud target, but a ~7x prevalence shift.
- Drain pattern (amount = oldbalanceOrg): 97.8% of frauds vs 1 of 2.76M legit TRANSFER/CASH_OUT — a simulator artefact.
- Night hours (0–6) fraud rate 2.03% vs 0.094%; `isFlaggedFraud` recall 0.19% (16 hits); origin accounts repeat in 0.29% of rows (gap G6 confirmed).
- Tests: 18 passed; CI green on PR #23 and on main.

### Design changes
- Mask `newbalanceOrig`, `newbalanceDest` and `isFlaggedFraud` in the P1.4 registry; `isFraud` is the label only.
- Drop the proposal feature "destination's prior CASH_OUT share after incoming TRANSFER": no TRANSFER → CASH_OUT chain exists through account IDs.
- P1.3: the split risk is prevalence shift, not test size; calibrate on the calibration period. P2.4 reports results with and without the drain feature.

### Obstacles & fixes
- PR #23 was closed by mistake right after opening; reopened, CI re-ran green.

### Next week
- P1.3 temporal split (#6), P1.4 feature registry and leakage-safe builder (#7).

### Spend: $0
