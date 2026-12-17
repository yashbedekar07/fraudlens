# FraudLens backlog

Prioritised list of plan steps (see [project_plan.md](project_plan.md)). Each open step has a GitHub issue with the same acceptance criteria, an owner and a milestone. Labels: `area:*`, `priority:P0..P2`, `type:*`. Issues are created by [`scripts/github/create_backlog.ps1`](../scripts/github/create_backlog.ps1).

Priorities: **P0** must have for the next tag, **P1** should have, **P2** nice to have. Update the *Issue*, *Opened* and *Closed / PR* columns when an issue is created or closed.

## Phase 0: repository and proposal (Week 1)

| ID | Priority | Feature | Acceptance criteria | Owner | Issue | Opened | Closed / PR |
|---|---|---|---|---|---|---|---|
| P0.1 | P0 | GitHub repository, access and protection | All three can push a branch; `main` protected (PR + 1 approval + Code Owner review, no force push or deletion) | Pankaj (done by Yash) | — | 2026-12-17 | 2026-12-17, [`9a28970`](https://github.com/yashbedekar07/fraudlens/commit/9a28970) |
| P0.2 | P0 | Proposal as the first commit | `git log --reverse` shows the proposal as commit #1 | Yash | — | 2026-12-17 | 2026-12-17, [`4993735`](https://github.com/yashbedekar07/fraudlens/commit/4993735) |
| P0.3 | P0 | Repository skeleton | Package, pyproject, requirements, Makefile + `make.ps1`; `make setup && make test` green | Pankaj (done by Yash) | — | 2026-12-17 | 2026-12-17, [#1](https://github.com/yashbedekar07/fraudlens/pull/1) |
| P0.4 | P0 | CI and quality gates | CI runs ruff check, ruff format --check, pytest on every PR; pre-commit with detect-secrets | Pankaj (done by Yash) | — | 2026-12-17 | 2026-12-17, [#3](https://github.com/yashbedekar07/fraudlens/pull/3) |
| P0.5 | P0 | Backlog with acceptance criteria | Labels, milestones v0.1/v0.2/v1.0, one issue per step P1.1–P2.10, this file | Abhinav (done by Yash) | — | 2026-12-17 | 2026-12-17, [#19](https://github.com/yashbedekar07/fraudlens/pull/19) |
| P0.6 | P0 | First README and PROGRESS entries | README v0, PROGRESS.md with a dated entry, CHANGELOG | Yash | — | 2026-12-17 | 2026-12-17, [#2](https://github.com/yashbedekar07/fraudlens/pull/2) |

## Phase 1: data, EDA and leakage audit (Weeks 2–3), milestone v0.1

| ID | Priority | Feature | Acceptance criteria | Owner | Issue | Opened | Closed / PR |
|---|---|---|---|---|---|---|---|
| P1.1 | P0 | Data access and licence | `make data` downloads, checks checksums and writes Parquet; licence recorded with date; no PaySim rows committed; CI uses only the synthetic fixture | Yash | [#4](https://github.com/yashbedekar07/fraudlens/issues/4) | 2026-12-17 | |
| P1.2 | P0 | EDA | `docs/eda_summary.md` states the imbalance, the time structure and the implications for split and features | Yash (pair Abhinav) | [#5](https://github.com/yashbedekar07/fraudlens/issues/5) | 2026-12-17 | |
| P1.3 | P0 | Temporal split | `configs/splits.yaml` contiguous by step; calibration and test each ≥ 300 frauds (target); justification and per-period class balance | Yash | [#6](https://github.com/yashbedekar07/fraudlens/issues/6) | 2026-12-17 | |
| P1.4 | P0 | Feature availability registry and leakage-safe builder | Registry YAML; builder refuses non-`pre_event` features; history uses strictly earlier steps; provenance per value | Yash | [#7](https://github.com/yashbedekar07/fraudlens/issues/7) | 2026-12-17 | |
| P1.5 | P0 | Leakage tests in CI | Column-set unit test, Hypothesis history property test, split test; green in CI | Pankaj | [#8](https://github.com/yashbedekar07/fraudlens/issues/8) | 2026-12-17 | |

## Phase 2: baseline, two models, calibration, evaluation (Weeks 3–5), milestone v0.1

| ID | Priority | Feature | Acceptance criteria | Owner | Issue | Opened | Closed / PR |
|---|---|---|---|---|---|---|---|
| P2.1 | P0 | Rule baseline | TRANSFER/CASH_OUT rule with T tuned on train only; rankable score; `isFlaggedFraud` as reference rule; explanation = rule fired | Abhinav | [#9](https://github.com/yashbedekar07/fraudlens/issues/9) | 2026-12-17 | |
| P2.2 | P0 | Model 1: logistic regression | scikit-learn pipeline; class weights vs none on calibration; coefficient × standardised value explanations | Yash | [#10](https://github.com/yashbedekar07/fraudlens/issues/10) | 2026-12-17 | |
| P2.3 | P0 | Model 2: LightGBM | CPU, seeded, time-series CV; TreeSHAP sums to raw margin | Yash | [#11](https://github.com/yashbedekar07/fraudlens/issues/11) | 2026-12-17 | |
| P2.4 | P0 | Leakage experiment | Leaky config with post-event balances; PR-AUC jump on test reported | Yash | [#12](https://github.com/yashbedekar07/fraudlens/issues/12) | 2026-12-17 | |
| P2.5 | P0 | Calibration | Platt vs isotonic by Brier score; reliability diagrams on test; "simulated risk estimate" label | Yash | [#13](https://github.com/yashbedekar07/fraudlens/issues/13) | 2026-12-17 | |
| P2.6 | P0 | Evaluation library: PR metrics, capacities, cost | PR-AUC, recall at precision 50%/80%; 3 capacities × 2 cost assumptions; bootstrap 95% intervals by day | Yash (co-author Pankaj) | [#14](https://github.com/yashbedekar07/fraudlens/issues/14) | 2026-12-17 | |
| P2.7 | P0 | Evaluation report generator | `make evaluate` rebuilds `docs/evaluation_report.md` from raw data; records time and peak RAM | Yash | [#15](https://github.com/yashbedekar07/fraudlens/issues/15) | 2026-12-17 | |
| P2.8 | P1 | Model registry | `artifacts/registry/<model>/<version>/` with hash, feature-set hash, split, window, metrics, git commit | Pankaj | [#16](https://github.com/yashbedekar07/fraudlens/issues/16) | 2026-12-17 | |
| P2.9 | P1 | Local LLM choice and zero-cost budget | Model answers a sample case on every laptop (or template / free-tier fallback); `docs/zero_cost_budget.md` | Abhinav | [#17](https://github.com/yashbedekar07/fraudlens/issues/17) | 2026-12-17 | |
| P2.10 | P0 | Tag v0.1: feasibility and baseline | Tag + release on 2027-01-10 with changelog and `make data && make evaluate` reproduction | Yash | [#18](https://github.com/yashbedekar07/fraudlens/issues/18) | 2026-12-17 | |

Later phases (P3–P7, milestones v0.2 and v1.0) get issues at the start of Phase 3.
