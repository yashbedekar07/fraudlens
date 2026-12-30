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

## 2026-12-26 (P1.3)

### Completed
- P1.3 Temporal split ([#6](https://github.com/yashbedekar07/fraudlens/issues/6), branch `feature/6-time-split`, committed locally, not pushed yet): `configs/splits.yaml` (train 1-400, calibration 401-500, test 501-600, later 601-743), `src/fraudlens/data/split.py` (split by `step` only, no shuffling, rejects overlaps, gaps, wrong order and out-of-range steps), `make split` / `.\make.ps1 split`, `docs/split.md` linked from `docs/eda.md`, fixture-only tests — Yash

### Experiments & results
- Full PaySim through `split_frame`: train 5,787,030 rows / 4,477 fraud (0.077%), calibration 274,777 / 1,084 (0.395%), test 197,240 / 1,052 (0.533%), later 103,573 / 1,600 (1.545%); rows add up to 6,362,620.
- Calibration and test both clear the 300-fraud target. Shifting the boundaries by ±50 steps keeps both above 1,000 frauds but does not remove the prevalence shift, so the proposal's boundaries stay.
- Tests: 43 passed, 3 skipped locally (Parquet tests, see below); ruff clean.

### Design changes
- Thresholds and score calibration are fitted on calibration only; test is final evaluation only; every metric is reported per period with its prevalence; `later` is a drift snapshot, never used for model selection.
- `pyyaml` added to requirements. EDA table corrected to "later 601-743" (PaySim's last step is 743; counts unchanged).

### Obstacles & fixes
- Windows Application Control now blocks pyarrow's Parquet DLL (`_parquet.pyd`), which worked on 2026-12-18. `data/processed/{train,calibration,test,later}.parquet` could not be written locally, and `docs/eda.md` was edited to match `eda_report.py` instead of being regenerated. The split numbers were computed with the same code from the raw CSV. Parquet tests skip locally with a reason and always run in CI (`CI=true`). Docker Desktop did not start, so it could not be used instead.

### Next week
- Run `make split` where Parquet loads (CI image or Docker), then P1.4 feature registry and leakage-safe builder (#7).

### Spend: $0

## 2026-12-29 (P1.3, Parquet files)

### Completed
- P1.3 finished ([#6](https://github.com/yashbedekar07/fraudlens/issues/6), branch `feature/phase-1-data`): the four files `data/processed/{train,calibration,test,later}.parquet` are written (git-ignored, never committed). README has WSL setup steps — Yash

### Experiments & results
- Recounted from the written files: train 5,787,030 rows / 4,477 fraud, calibration 274,777 / 1,084, test 197,240 / 1,052, later 103,573 / 1,600. They add up to the full file (6,362,620 / 8,213) and match the 2026-12-26 numbers.
- `docs/eda.md` regenerated with `scripts/eda_report.py`: no difference, so the hand edit of 2026-12-26 was correct. The figures show the same content; only the PNG encoding changed with the matplotlib version, so the committed figures stay.
- Tests in WSL: 46 passed, 0 skipped (the 3 Parquet tests now run); ruff clean.

### Design changes
- Python now runs in WSL Ubuntu, git stays on Windows.

### Obstacles & fixes
- Windows blocks pyarrow's Parquet DLL. WSL 2 runs the Linux build of pyarrow, so no Windows security setting was changed. Ubuntu needed the `python3-venv` package first.

### Next week
- P1.4 feature registry and leakage-safe builder (#7), then P1.5 leakage tests (#8).

### Spend: $0

## 2026-12-29 (P1.4)

### Completed
- P1.4 Feature registry and leakage-safe builder ([#7](https://github.com/yashbedekar07/fraudlens/issues/7), branch `feature/phase-1-data`): `configs/feature_registry.yaml` (all 11 raw columns and 6 derived features with availability, source and window), `src/fraudlens/features/builder.py` (refuses anything that is not `pre_event`, keeps the source text of every feature), `docs/features.md` — Yash

### Experiments & results
- Two feature sets on all 6,362,620 rows: `with_drain` (10 features) and `without_drain` (7).
- Destination history (previous 24 steps) covers 55.7% of TRANSFER + CASH_OUT rows overall, but it falls by period: train 59.4%, calibration 31.2%, test 4.7%, later 3.0%. Checked against a separate brute-force calculation on 2,500 real rows: 0 mismatches.
- Origin history in the same window would cover 0.02% of rows.
- The drain flag is 1 for 8,018 of 8,213 frauds (97.6%) and 1 of 2,762,196 legitimate TRANSFER/CASH_OUT rows. The EDA's 97.8% also counts 16 zero-amount frauds, which the feature does not.

### Design changes
- `without_drain` also leaves out `oldbalanceOrg`, because amount and origin balance together give the drain flag exactly.
- Origin history and the TRANSFER-then-CASH_OUT feature are left out (almost no coverage, and none).
- Amounts are added up in whole cents, so results are exact and do not depend on later rows through float rounding.

### Obstacles & fixes
- Open for Phase 2: the drop in history coverage after step 400 may cause false alarms in test. "Destination seen in any earlier step" stays at 82-85% in every period and is the candidate replacement.

### Next week
- P1.5 leakage tests (#8).

### Spend: $0

## 2026-12-29 (P1.5)

### Completed
- P1.5 Leakage tests in CI ([#8](https://github.com/yashbedekar07/fraudlens/issues/8), branch `feature/phase-1-data`): `tests/test_leakage.py` with column tests, a Hypothesis property test for the history features and a period test; `hypothesis` added to `requirements-dev.txt` — Yash

### Experiments & results
- Tests in WSL: 93 passed, 0 skipped; ruff clean.
- A temporary copy of the code was broken in five ways (current step counted, later steps counted, masked fields allowed, label added to the model columns, overlapping periods). The leakage tests failed for all five and passed on the unchanged copy. The copy was deleted.

### Design changes
- None. CI still uses only synthetic data: the fixture and rows made up inside the tests.

### Obstacles & fixes
- Open for P2.5: the calibrator does not exist yet, so "the calibrator never sees test rows" is only covered by the check that periods share no step.

### Next week
- Phase 1 pull request, then Phase 2 with P2.1 rule baseline (#9).

### Spend: $0

## 2026-12-29 (design changes)

### Completed
- Three design changes recorded here and in [docs/proposal.md](docs/proposal.md#design-changes-since-version-11). README status and CHANGELOG updated — Yash

### Experiments & results
- None. Nothing was built in this step. Tests: 93 passed; ruff clean.

### Design changes
- **The repository is public** (since 2026-12-18; the proposal said private).
- **WSL instead of Docker:** Python runs in WSL Ubuntu, git on Windows.
- **Streamlit replaces React** for the UI and the deployment.

### Obstacles & fixes
- Open decisions that follow from this: how the database runs without Docker, where Streamlit is deployed at no cost, and what replaces the frontend tests that assumed React.

### Next week
- Phase 2, starting with P2.1 rule baseline (#9).

### Spend: $0

## 2026-12-30 (P2.1)

### Completed
- P2.1 Rule baseline ([#9](https://github.com/yashbedekar07/fraudlens/issues/9), branch `feature/phase-2-models`): `src/fraudlens/models/rules.py` (rankable score, tie-break, which rules fired), `src/fraudlens/eval/ranking.py` (one shared queue order), `scripts/select_models.py` (reads no row after step 500), `docs/model_selection.md` — Yash

### Experiments & results
- T = 7,500,000, tuned on train only. On calibration: PR-AUC 0.130; all 1,084 frauds are flagged, together with 102,766 legitimate rows.
- `isFlaggedFraud` flags 2 of 1,084 calibration frauds.
- Tests in WSL: 108 passed, 0 skipped; ruff clean.

### Design changes
- None. `amount >= 0.99 * oldbalanceOrg` is used as planned, although it also fires for 90.3% of legitimate TRANSFER/CASH_OUT rows in train.

### Obstacles & fixes
- The first candidate list ended at the best value, so it was extended to 50 million; the best T is now inside the range.

### Next week
- P2.2 logistic regression (#10).

### Spend: $0

## 2026-12-30 (P2.2)

### Completed
- P2.2 Logistic regression ([#10](https://github.com/yashbedekar07/fraudlens/issues/10), branch `feature/phase-2-models`): `src/fraudlens/models/logistic.py` with explanations per row; new feature `dest_seen_before` in the registry (version 2) and builder, covered by the leakage tests — Yash

### Experiments & results
- PR-AUC on calibration, balanced weights vs none: 0.9986 vs 0.9982 (with_drain), 0.357 vs 0.337 (without_drain). Balanced is chosen.
- The drain flag alone nearly solves the simulated task; without it the model is much weaker.
- The leakage tests were run on two broken temporary copies of the new feature (same step counted, later steps counted). Both were caught.
- Tests in WSL: 127 passed, 0 skipped; ruff clean.

### Design changes
- History windows may start at `first_step` (the whole past). They must still end at -1 or earlier.

### Obstacles & fixes
- scikit-learn 1.10 deprecates the `C` option, so the default regularisation is used.

### Next week
- P2.3 LightGBM (#11).

### Spend: $0

## 2026-12-30 (P2.1 correction)

### Completed
- P2.1 Rule baseline corrected ([#9](https://github.com/yashbedekar07/fraudlens/issues/9), branch `feature/phase-2-models`): the balance rule is now `oldbalanceOrg > 0 AND 0.99 * oldbalanceOrg <= amount <= 1.01 * oldbalanceOrg`; new version with type and amount only; tests for zero balance, amount above the balance and amount equal to the balance; plan step P2.1 updated — Yash

### Experiments & results
- Train, TRANSFER/CASH_OUT: the old rule fired for 90.27% of legitimate rows and 98.7% of frauds; the new one for 0.14% and 97.9%.
- PR-AUC on calibration: old rule 0.130, corrected rule 0.960, amount only 0.137.
- T was tuned again on train: 100 for both versions. The amount threshold does not help as a filter; the best rule queue is "whole balance moved first, then larger amounts first".
- Tests in WSL: 144 passed, 0 skipped (240 with the unfinished work for the next steps); ruff clean.

### Design changes
- The rule in the plan was changed because it did not say what was meant: an amount far above the balance, or an empty account, is not "the whole balance". The correction makes the baseline much stronger and the comparison with the models fair.
- Models trained `without_drain` are compared with the amount-only rule as well.
- The change was made before any row of test or later was scored.

### Obstacles & fixes
- The replaced numbers in the entry "2026-12-30 (P2.1)" (T = 7,500,000, PR-AUC 0.130) belong to the old rule.

### Next week
- P2.3 LightGBM (#11).

### Spend: $0

## 2026-12-30 (P2.3)

### Completed
- P2.3 LightGBM ([#11](https://github.com/yashbedekar07/fraudlens/issues/11), branch `feature/phase-2-models`): `src/fraudlens/models/gbm.py` with TreeSHAP explanations and the additivity test; time-ordered search inside train; comparison of four history options; feature registry version 3 — Yash

### Experiments & results
- Chosen: 63 leaves, 1,000 rows per leaf, L2 = 10, 200 rounds (mean PR-AUC 0.755 over 3 folds and 2 feature sets).
- PR-AUC on calibration, LightGBM without_drain: seen before 0.642, none 0.618, 24 steps 0.616, both 0.572. Logistic regression gives the same winner.
- Tests in WSL: 156 passed, 0 skipped; ruff clean.

### Design changes
- `dest_seen_before` replaces the two 24-step history features in both feature sets. Their coverage falls from 59% (train) to 5% (test), and they did not beat having no history.

### Obstacles & fixes
- LightGBM needs the system library libgomp, which Ubuntu in WSL does not have by default. The README now lists `libgomp1`, and the import error says how to install it.
- Small leaves without an L2 penalty made LightGBM unstable on 0.08% fraud; the search shows it.

### Next week
- P2.5 calibration (#13).

### Spend: $0

## 2026-12-30 (P2.5)

### Completed
- P2.5 Calibration ([#13](https://github.com/yashbedekar07/fraudlens/issues/13), branch `feature/phase-2-models`): `src/fraudlens/models/calibration.py` with Platt and isotonic; the output is always named "simulated risk estimate" — Yash

### Experiments & results
- Fitted on steps 401-450, compared on 451-500 by Brier score: isotonic for logistic regression, Platt for LightGBM, for both feature sets.
- Tests in WSL: 174 passed, 0 skipped; ruff clean. One wrong row from train, test or later is enough to make the calibrator refuse.

### Design changes
- The queue is ordered by the raw score, not by the estimate, because isotonic calibration creates many equal values.

### Obstacles & fixes
- Fraud becomes more common after the calibration period, so the estimates will probably be too low in test. The evaluation report has to show this.

### Next week
- P2.6 evaluation library (#14) and P2.8 model registry (#16).

### Spend: $0

## 2026-12-30 (P2.6, P2.8)

### Completed
- P2.6 Evaluation library ([#14](https://github.com/yashbedekar07/fraudlens/issues/14), branch `feature/phase-2-models`): `src/fraudlens/eval/` with PR-AUC, recall at 50% and 80% precision, ROC-AUC, Brier score, class balance, review capacities, expected cost and block bootstrap; `configs/costs.yaml` — Yash
- P2.8 Model registry ([#16](https://github.com/yashbedekar07/fraudlens/issues/16)): `src/fraudlens/models/registry.py`, one folder per model and version with SHA-256, feature registry version and hash, split, training window, metrics, time and git commit. Loading fails if the hash is wrong — Yash
- **All choices frozen** in `configs/final_models.yaml` before any row of test or later was scored — Yash

### Experiments & results
- No new results: nothing was scored on test or later.
- Tests in WSL: 217 passed, 0 skipped; ruff clean.

### Design changes
- Bootstrap intervals resample blocks of 4 steps, not days, because test covers only about 4 days.
- The pairs that are compared on cost are frozen too: LightGBM `with_drain` against the corrected rule decides the proposal's target; LightGBM `without_drain` is compared with the amount-only rule.
- Instead of a "prevalence-adjusted cost" the report gives PR-AUC weighted to one common fraud rate (docs/split.md updated).

### Obstacles & fixes
- Every unit cost is our own assumption, because PaySim has no cost data. They are labelled as such in the config.

### Next week
- P2.4 and P2.7: score test once and write the report (#12, #15).

### Spend: $0

## 2026-12-30 (P2.4, P2.7)

### Completed
- P2.4 Leakage experiment ([#12](https://github.com/yashbedekar07/fraudlens/issues/12), branch `feature/phase-2-models`): both models trained again with the balances after the transaction, in a separate config that the normal registry, builder and model registry refuse — Yash
- P2.7 Evaluation report ([#15](https://github.com/yashbedekar07/fraudlens/issues/15)): `make evaluate` and `.\make.ps1 evaluate` run everything and write [docs/evaluation_report.md](docs/evaluation_report.md) — Yash

### Experiments & results
- **The proposal's target is not met.** At 100 reviews per day the corrected rule is cheaper than LightGBM `with_drain` (290 against 371 million). At 500 and 2,000 per day they are practically equal.
- Without the drain signal, LightGBM costs less than the amount-only rule at all three capacities (at 100 per day not clearly).
- PR-AUC on test: rule 0.970, logistic regression 0.999, LightGBM 1.000; without the drain signal 0.096, 0.246 and 0.610.
- Leakage: the balances after the transaction lift PR-AUC without the drain signal from 0.246 to 0.598 (logistic regression) and from 0.610 to 0.818 (LightGBM).
- Two full runs through `make.ps1` gave an identical `metrics.json`: 4.2 and 4.4 minutes, 3.5 GB peak memory.
- Tests in WSL: 224 passed, 0 skipped; ruff clean.

### Design changes
- Nothing was retuned after the test period was scored.
- The queue is ordered by the raw score. A test now fails if calibrated values reach the queue.
- Idea, not tested: order the queue by risk estimate times amount. Test and later have both been scored, so no unused PaySim period remains; any future result is exploratory, not a confirmed improvement.

### Obstacles & fixes
- LightGBM needs `libgomp1` in Ubuntu. Before it was installed, one repeat run failed at the start; it was not counted. Pankaj and Abhinav need it too (README).

### Next week
- P2.9 local AI model (#17) and P2.10 release v0.1 (#18).

### Spend: $0

## 2026-12-30 (P2.9)

### Completed
- P2.9 Local AI model, preparation only ([#17](https://github.com/yashbedekar07/fraudlens/issues/17), branch `feature/phase-2-models`): `scripts/llm_benchmark.py` with 10 synthetic evidence objects and 10 red-team prompts; `docs/zero_cost_budget.md` with every tool, its free plan, the date checked and install steps for the three laptops — Yash

### Experiments & results
- **The benchmark was not run**, because Ollama is not installed on this laptop. The results table is marked "not run".
- Tests in WSL: 242 passed, 0 skipped; ruff clean. The tests check the benchmark script itself, without a model.

### Obstacles & fixes
- Issue #17 stays open until the benchmark has been run on all three laptops.

### Next week
- P2.10 release v0.1 (#18).

### Spend: $0

## 2026-12-30 (P2.10)

### Completed
- P2.10 Release v0.1, preparation only ([#18](https://github.com/yashbedekar07/fraudlens/issues/18), branch `feature/phase-2-models`): `docs/release_notes/v0.1.md`, CHANGELOG section 0.1.0, README with `make evaluate`, package version 0.1.0 — Yash

### Experiments & results
- No new results.
- Tests in WSL: 242 passed, 0 skipped; ruff clean.

### Obstacles & fixes
- The tag and the GitHub release are not created yet. #18 stays open until then.
- The proposal's cost target is not met; the release notes say so.

### Next week
- Merge Phase 2, run the local AI benchmark on three laptops (#17), publish v0.1 on 2027-01-10, start P3.1.

### Spend: $0

## 2026-12-30 (Phase 3A: design changes)

### Completed
- Design changes for Phase 3 recorded in `docs/proposal.md` and `docs/project_plan.md`, with reason and downside of each (branch `feature/phase-3a-backend`) — Yash

### Design changes
- SQLite instead of PostgreSQL in Docker. Downside: one writer at a time and no grants, so append-only rests on triggers. The code stays portable to PostgreSQL.
- A Python service layer called by Streamlit instead of FastAPI and JWT. Downside: other programs cannot use the backend, and every function must check permissions itself.
- Streamlit's `AppTest` instead of Playwright. Downside: no real browser, so layout must be checked by hand.
- No `docker compose`. Downside: each laptop needs the WSL setup.

### Experiments & results
- SQLite on `/mnt/d` against the WSL home folder: 500,000 inserted rows took 3 to 10 seconds against 0.3 seconds; 300 times open and read took 2.6 seconds against 0.01. The database file will be in the home folder.
- Tests in WSL: 242 passed, 0 skipped; ruff clean.

### Next week
- P3.1 database.

### Spend: $0

## 2026-12-30 (P3.1 database)

### Completed
- P3.1 `src/fraudlens/db/`: the 12 planned tables plus `known_destinations` and `app_state`, the first Alembic migration, foreign keys on, `.env.example` — Yash
- `decisions` and `audit_log` are append-only through triggers, tested with raw SQL. The same triggers protect imports, transactions, features, model versions, scores, explanations, policies and transcripts, because they explain past decisions.

### Design changes
- `fraudlens.api` is now `fraudlens.services` (no FastAPI). `fastapi` and `uvicorn` removed from the requirements; `sqlalchemy`, `alembic` and `python-dotenv` added.
- The database file is in the WSL home folder, not on `/mnt/d` (much slower there).

### Obstacles & fixes
- SQLite's `INSERT OR REPLACE` deletes the old row without the delete trigger. An extra trigger rejects it, and a test covers it.
- PostgreSQL: the migration is written for it and its SQL is generated in a test, but it has not run on a real PostgreSQL server.

### Next week
- P3.2 import and validation.

### Spend: $0

## 2026-12-30 (P3.2 import and validation)

### Completed
- P3.2 `src/fraudlens/ingest/`: file checks with every bad row and all its reasons, all-or-nothing saving, keyed hashes for account IDs, destination history — Yash

### Experiments & results
- No row of the real PaySim data is a duplicate in the seven columns we keep, and 16 rows have amount 0. So the duplicate rule and `amount >= 0` reject no real row.
- Destination history for steps 1 to 600: 6,259,047 rows give 2,676,208 hashed destinations, 120 MB, loaded once in 25 seconds.

### Design changes
- Reports never repeat a value from the file, because a shifted column could contain an account ID.
- `isFraud`, `isFlaggedFraud`, `newbalanceOrig` and `newbalanceDest` are dropped without being read, and the report says so.
- The database remembers a check value of the hash key. Another key is refused, otherwise every account would get a second hash.
- Files with a gap before them, or older than what is loaded, are accepted with a warning. Saved scores never change afterwards.

### Next week
- P3.3 scoring and explanations.

### Spend: $0

## 2026-12-30 (P3.3 scoring and explanations)

### Completed
- P3.3 `src/fraudlens/scoring/`: models only through the registry with its hash check, stored features, scores and explanations for all six models, versioned policies and the review queue — Yash
- `scripts/check_app_scores.py` compares the app with the offline pipeline on real rows. It reads no labels and calculates no quality metric.
- Small demo models trained on the synthetic fixture (`src/fraudlens/demo/`), marked `demo-` and kept in their own folder.

### Experiments & results
- 100,000 real rows from the start of the test period: all nine features, all raw scores and all estimates are exactly equal to the offline pipeline. Base plus contributions equals the raw score within 0.00000003.
- Import plus scoring of these 100,000 rows with six models: 46.7 seconds (target: under 2 minutes). The database grows by 447 MB, mostly explanations.

### Design changes
- The app uses the offline feature builder and model classes themselves, so there is no second implementation.
- An import and its scores are one database transaction.
- If a day arrives in several files, each file opens only the cases left for the hours covered so far. The cases can then differ from ranking the whole day at once; with whole days they are the same as in the evaluation report.
- A new model version scores all saved transactions from the saved features before a policy can use it.

### Next week
- P3.4 login, roles and redaction.

### Spend: $0

## 2026-12-30 (P3.4 login, roles and redaction)

### Completed
- P3.4 `src/fraudlens/services/`: login with scrypt password hashes (Python standard library), a role check inside every service function, an audit log of all changes and refused calls, and `src/fraudlens/redaction.py` for logs — Yash
- Tests: every role against every service function, with the expected permissions written out by hand. A test fails if a public function has no permission check.

### Design changes
- The role is read from the database on every call, so a deactivated user or a wrong role from a screen is refused at once.
- The analyst may open cases read-only, because journey J5 (compare models) needs it.
- An investigator gets the same answer for a case of someone else and for a case that does not exist.
- A failed login does not save the typed username, because people sometimes type a password there.
- Redaction works on the finished log line, so tracebacks and logs of libraries are covered. It also removes the hashed account IDs.

### Known limits
- During a large import other users can read, but their decisions wait until it is finished (about 50 seconds for 100,000 rows), because SQLite has one writer at a time.
- No limit on login attempts yet. It is needed before an online version.

### Next week
- P3.8 decisions and escalation.

### Spend: $0

## 2026-12-30 (P3.8 decisions and escalation)

### Completed
- P3.8 `src/fraudlens/services/decisions.py`: take, assign, clear, escalate, confirm, return and correct, with six reason codes, a history per case and conflict detection — Yash

### Experiments & results
- Two people acting on the same case at the same moment, over two database connections, 20 rounds: each time one change was saved, the other person got a conflict error, and no decision was lost or saved twice.

### Design changes
- Reason code "rapid transfer-then-cash-out" is left out: PaySim has no such chain between accounts.
- A note is required to escalate and to return a case, so the next person knows why.
- A correction can change the reason and the note of one's own decision, but not the status.
- A decision stores the explanation that was on the screen. It fixes the model version.

### Open question
- "Returned" is a final status, as planned. If the investigator should work on a returned case again, the workflow needs one more step, "Returned -> In review".

### Next week
- P3.9 seed data and the backend journeys of P3.10.

### Spend: $0

## 2026-12-30 (P3.9 demo data and P3.10 backend journeys)

### Completed
- `make seed-demo` and `make seed-demo-real` (also in `make.ps1`): key, database, five users with random passwords, models, default policy (LightGBM `without_drain`, 500 reviews per day) and one imported batch — Yash
- Backend tests for journeys J1 and J3, and for the malformed file and the decision conflict of J6 (`tests/test_journeys.py`). The screens and the assistant part of J6 follow in Phase 3B.

### Experiments & results
- `make seed-demo` works in a clean copy of the repository without PaySim, through `make` and through `make.ps1`: 3,086 synthetic rows, 1,000 cases, 4 seconds, 7 MB.
- `make seed-demo-real`, tested in a temporary folder: the 13,885 real rows of steps 601 to 624, 500 cases, 35 seconds, 151 MB (120 MB of it is the destination history).

### Design changes
- The database is built in a new file and moved into place at the end, so an interrupted run leaves nothing half finished. A reset renames the old database instead of deleting it.

### Obstacles & fixes
- In the first demo batch 920 of 1,000 cases were payments: in the synthetic data only payments and frauds go to accounts with balance 0, and the demo model learned that. The batch now has few payments, and 83% of the cases are TRANSFER or CASH_OUT.

### Known limits
- The demo models were trained on 5,000 synthetic rows and are not evaluated. Do not use their scores in results.

### Next week
- Phase 3B: Streamlit screens (P3.5, P3.6) and the assistant (P3.7).

### Spend: $0

## 2026-12-30 (P3.5 investigator screens)

### Completed
- `src/fraudlens/ui`: login, review queue and case page in Streamlit, started with `make app` or `.\make.ps1 app` — Yash
- Queue: filters by status, type, amount, simulated risk estimate, day and model; search by case ID; assign to me.
- Case: transaction, earlier transactions to the recipient (strictly earlier steps), saved model signals, decision, supervisor assignment, correction and history. The simulated-system banner is on every page.

### Experiments & results
- 22 screen tests with Streamlit's `AppTest`, among them journey J2 without the assistant, the escalation to the supervisor and the conflict of J6.
- Checked by hand in a real browser with a temporary demo database: login, filter, select a row, take, clear and escalate a case.

### Design changes
- The change is saved with the case version that was on the screen, so a conflict is found even though Streamlit reads the case again on every click. After a conflict the note is shown again, so it is not lost.
- Notes are shown as plain text, never as Markdown, so a note cannot add links or images.
- The case page shows the signals of the queue's model in a simple table. The evidence panel with bars, the false-positive note and the model comparison are P3.6.

### Obstacles & fixes
- The browser check showed what `AppTest` cannot: texts that were cut off, and messages at the top while the user is at the bottom. The page was reordered, and messages now appear next to the decision.
- Streamlit needs pyarrow below 27, so pip changed it from 27.0.0 to 26.0.1. All tests pass with it.

### Known limits
- Reloading the browser page logs the user out, because Streamlit keeps the login only for the open page.
- `AppTest` cannot select a table row, so that step is only checked by hand. The search by case ID is tested.

### Next week
- P3.6 evidence panel and model comparison.

### Spend: $0

## 2026-12-30 (gaps before P3.6)

### Completed
- `main` with the merged PR #39 is in this branch; all 490 tests passed after the merge — Yash
- "Returned → In review": the assigned investigator can continue a returned case, and the supervisor can give it to someone else.
- Login limit: five wrong passwords in a row lock the account for 15 minutes, also for the right password. The count comes from the audit log, so a restart does not reset it. The message is the same for a wrong name, a wrong password and a locked account.
- Imports page: the analyst checks a file, sees every bad row with its reason, then imports and scores it. Supervisor and auditor see the list only.
- Pages "Models and policies" and "Audit log" to read. The auditor has no button that changes anything.
- `requirements.txt`: pyarrow is limited to the range that Streamlit 1.69 accepts (below 27, not 25.0.0). Checked with a clean install on Python 3.11: Streamlit 1.69.0 with pyarrow 26.0.1, `pip check` clean, screen tests pass.

### Known limits
- Anyone who can reach the login page can lock a demo account for 15 minutes. The app only listens on the own computer, so this is accepted for now; an online version needs a limit per address as well.

### Spend: $0

## 2026-12-30 (P3.6 evidence panel and model comparison)

### Completed
- `src/fraudlens/evidence.py`: readable signal names, a fixed summary of the strongest signals, and common legitimate reasons for each signal. No AI model writes these texts — Yash
- Case page: summary, contribution bars, table with value, contribution and source, the "common legitimate reasons" note, and the model version with its calibration.
- Tab "Compare models": rule, logistic regression and LightGBM for the same case, with score, version, contributions and summary. The two feature sets are never mixed, so each model is compared with the rule that sees the same signals.

### Design changes
- Contributions of different models are shown side by side, but the page says that only sign and order inside one model can be compared: each model has its own scale.
- The bars use direction and colour, so the sign can be read without seeing colours.

### Spend: $0

## 2026-12-30 (P3.7 assistant with guardrails)

### Completed
- Adapters for Ollama (default), Groq and none, set in `.env` — Yash
- Four read-only tools: case evidence, model comparison, account history, explain a feature. They only look things up in an object that is made before the model starts, so there is no way to the database, another case or a decision.
- Filter for every answer: accusations, advice on what to decide, numbers or features that are not in the evidence, missing or unknown sources, other languages. A blocked answer is replaced by the fixed summary and the reason is saved.
- Questions about guilt or about what to decide are declined without asking the model.
- Every question is saved with case, model version, evidence hash, language model and fallback reason; the newest one on the screen is saved with the decision.
- Migration `0002` adds two columns. The app updates an older demo database when it starts.

### Experiments & results
- All 10 red-team prompts, each with four deliberately bad answers of a fake model: every one was replaced by the fixed summary.
- The fixed summary passes the same filter for all 100 test cases.
- **Not run with a real language model:** Ollama is not installed on this laptop (issue #17), and Groq was not called. Speed, tool use and the share of blocked answers are unknown.

### Design changes
- The tools take no case number, unlike in the benchmark, so the model cannot ask for another case.
- The filter also blocks careful sentences such as "I cannot say that they are a criminal". A wrongly blocked answer only costs the AI text; the investigator still gets the summary.
- The model is called outside of any database transaction, so a slow model does not block other users.

### Known limits
- The filter checks words and numbers, not meaning. A right number in a wrong sentence can pass.
- Summaries are saved after the first question, but not made in advance for the demo cases: that needs a running model.

### Spend: $0

## 2026-12-30 (P3.10 journey tests J1 to J4)

### Completed
- J1, J2, J3, J6a, J6b and J6c run through the backend and through the screens (`AppTest`). J1 through the screens is the import page with a bad file and then the corrected one — Yash
- J4 started in the backend: the supervisor sets a new policy, the queue gets the order of the new model, the next import uses the new capacity, and every case still shows the policy that opened it. Other roles are refused.

### Not done
- The console of J4, with precision, recall and cost for each setting, is Phase 4. So is J5's monitoring; its model comparison is done (P3.6).

### Spend: $0

## 2026-12-30 (P3.9 demo script)

### Completed
- `docs/demo.md`: 11 steps from a file with errors to the audit log, with what to show and what to do if something fails — Yash
- `make seed-demo` also writes two small invented files for the import, one of them with three errors, to `artifacts/demo_files/` (ignored by git). A test checks that they behave as the script says.

### Not done
- Nobody except the author has gone through the script on another laptop yet. That is part of P3.11.

### Spend: $0

## 2026-12-30 (P3.11 v0.2 prepared)

### Completed
- `docs/release_notes/v0.2.md` with new functions, demo commands, limits and a checklist before the tag — Yash

### Not done
- The teach-back, the test on a clean laptop of another member, and the tag. The version stays 0.1.0 until then.

### Spend: $0

## 2026-12-30 (Phase 3B check: screens and login)

### Completed
- Compared Phase 3B with the full requirements list and closed the gaps in the screens — Yash
- A test puts recognisable values into `isFraud`, `isFlaggedFraud`, `newbalanceOrig` and `newbalanceDest`, imports the file through the screen, and looks for them on every page of every role, including tables (the download button exports the same table) and error messages. The import page names the dropped columns, but never shows a value.
- Unexpected errors show one plain sentence; details go to the redacted log. Wrong settings, a missing key and a damaged database have their own message.
- Database code and role checks moved from the screens to the services (`App.open`, `may`, `available_actions`). A test fails if they come back.
- The login lock counts the typed name, so names that do not exist are locked in the same way. The name itself is not saved, only a keyed hash.

### Problems and solutions
- The first version of `may` looked services up by name and failed when their module was not loaded yet. It now takes the function itself.

### Spend: $0

## 2026-12-30 (Phase 3B check: evidence and assistant)

### Completed
- Contribution bars show the value of each signal and a signed number, so nothing depends on the colour alone. Red and blue passed a colour-blindness check (smallest distance 21.6, needed 8) — Yash
- The evidence panel names the saved calibration method (Platt scaling or isotonic regression).
- The comparison says that raw scores of different models cannot be compared, and shows the queue rank of the case for each model. A test makes every model the active one and compares the ranks with the real queue.
- `LLM_PROVIDER` is now `none` by default. A language model is only used after someone switches it on in `.env`.
- New test: an instruction hidden in a case note never reaches the model, and an answer that follows it anyway is blocked.

### Spend: $0

## 2026-12-30 (Phase 3B, online version)

### Completed
- The app can start on Streamlit Community Cloud: `src/fraudlens/ui/online_app.py` takes the five passwords from the Streamlit secrets, makes a new synthetic database at every start and uses no AI model. **Not deployed.** — Yash
- Every page of the online version says that decisions and imports are reset when the app restarts.
- [docs/deployment.md](docs/deployment.md) has the clicks, limits and sources (official Streamlit pages, read on 2026-12-30).

### Experiments & results
- Started from a copy without an installed package: login page after 3 seconds, 336 MB of memory (laptop, one visitor).

### Design changes
- `make app` now sets the address `localhost` itself. It is no longer in `.streamlit/config.toml`, because the hosting service reads that file too.

### Obstacles & fixes
- LightGBM needs the system library `libgomp1`; `packages.txt` asks the hosting service to install it.

### Next
- Clean copy, load times, browser test of the import and screenshots.

### Spend: $0

## 2026-12-30 (Phase 3B, demo checks)

### Completed
- Clean copy: a new folder, a new home folder and a new Python environment. `.\make.ps1 seed-demo` and `.\make.ps1 app` both worked; they call `make` in WSL. Same laptop, so the test by another member is still open — Yash
- Import form in a real browser: the file with errors showed rows 5, 12 and 27 and no import button; the good file gave 60 transactions, 6 models and 60 cases.
- Ten screenshots in `docs/figures/app`, synthetic data only.

### Experiments & results
- Queue: median 0.12 s, slowest 0.13 s (target under 1 s). Case page: median 0.16 s, slowest 0.53 s (target under 2 s). 20 runs each, 1,000 cases, without the drawing time of the browser.
- The one skipped test in local checks is `test_local_files_are_ignored_by_git`. It asks git, and the checks run on an exported copy without a git folder. It runs in the repository itself and in CI.

### Problems and solutions
- The first clean-copy run used the main project folder by mistake and created a demo database there. It contained no logins or decisions and was removed; the real models were not touched.

### Spend: $0

## 2026-12-30 (Phase 3B, teach-back questions)

### Completed
- [docs/teach_back_1.md](docs/teach_back_1.md): ten questions with answers about data, models, backend, screens and assistant, with a table to record who explained what — Yash

### Not done
- The teach-back itself, the test by another member on a clean laptop, a real language model (#17), the online deployment, and the tag v0.2.

### Spend: $0
