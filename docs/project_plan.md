# FraudLens: Step-by-Step Execution Plan (repo → v1.0)

**Course:** PW26 DSC02 DL_GenAI_90 · Group project 4 · **Plan version:** 1.0 · **Written:** 6 Dec 2026
**Team:** Yash David Bedekar · Pankaj Kailas Kumawat · Abhinav Reddy Tirumala
**Companion document:** `docs/proposal.md` (this plan follows its stack, architecture, journeys and milestones; deviations are listed in §2).

> **Deadline caveat.** The exact presentation dates are not known. This plan assumes Week 1 starts **Mon 7 Dec 2026**, 12 build weeks (with reduced capacity over the holidays), **v1.0 on Sun 28 Feb 2027**, and presentations in the two weeks after (**1–14 Mar 2027**). As soon as the real date is announced, re-anchor the calendar in §4 and, if it is earlier, apply the compression rules in §13.

> **Owner assignment is a proposal.** Areas follow the proposal's Member A/B/C split: **Yash = ML & data lead (A)**, **Pankaj = backend & platform lead (B)**, **Abhinav = product, frontend & LLM lead (C)**. Swap names freely; the plan still works as long as each person keeps one primary area, one secondary (review) area and the cross-area tasks marked ★.

---

## Contents

1. How to read this plan
2. What the new requirements change in the proposal (gaps)
3. Roles, ownership and "everyone understands everything"
4. Calendar at a glance
5. Phase 0 — Repository and proposal (Week 1)
6. Phase 1 — Data, EDA and leakage audit (Weeks 2–3)
7. Phase 2 — Baseline, two models, calibration, evaluation → **v0.1** (Weeks 3–5)
8. Phase 3 — Backend, investigator UI, workflow, assistant → **v0.2** (Weeks 6–8)
9. Phase 4 — Supervisor console and monitoring (Week 9)
10. Phase 5 — Evaluation evidence: fidelity, red-team, 20 hard cases, model card (Week 10)
11. Phase 6 — Usability review, hardening, journey tests (Week 11)
12. Phase 7 — **v1.0** release, documentation, demo, presentation (Weeks 12–14)
13. If the deadline is earlier: compression rules
14. Weekly rituals (PROGRESS.md, backlog, reviews)
15. Requirement → step traceability checklist
16. Definition of done per tag

---

## 1. How to read this plan

- Steps are numbered **P‹phase›.‹n›** (e.g. P2.4). Each has an **owner**, a **reviewer**, a **done-when** test, and usually a GitHub issue.
- **★** marks cross-area tasks deliberately given to someone outside their main area so every member makes real contributions across the system.
- Every step ends with: code merged via PR → linked issue closed → line added to `PROGRESS.md`.
- Commands assume macOS/Linux with Python 3.11+, Node 20+, Docker, `git`, the GitHub CLI `gh`, the Kaggle CLI, and (from Phase 3) Ollama. Everything is free; see the zero-cost rule below.

---

## 2. What the new requirements change in the proposal (gaps to close)

The proposal already covers most of the brief. Reading it against the full requirement list reveals these gaps; each is fixed by the step in brackets.

| # | Gap | Fix |
|---|---|---|
| G1 | Member names, contacts and final role split are placeholders; the proposal must be complete **before** it is the first commit | P0.2 |
| G2 | Milestones are relative weeks only; no dates; holidays not accounted for | §4 calendar; v0.1 moves from week 4 to week 5 because of the holiday break |
| G3 | No concrete **prioritised backlog with acceptance criteria** (only mentioned) | P0.5: `docs/BACKLOG.md` + GitHub issues with labels, milestones, priorities |
| G4 | No `CHANGELOG.md` / release-note process for tags | P0.4, §16 |
| G5 | **PaySim time structure is uneven.** Transaction volume is concentrated in the first ~400 steps and later steps are sparse with a much higher fraud share **[verify in EDA]**. The proposed split (1–400 / 401–500 / 501–600 / 601–744) may give a tiny, unrepresentative test set | P1.3: choose boundaries from EDA (by step but with minimum row and fraud counts); report prevalence per period; prevalence-adjusted cost |
| G6 | **Origin accounts almost never repeat** in PaySim **[verify]**, so origin "history" features will be nearly empty; destination history is the useful one | P1.2/P1.4: measure reuse first; keep only features with real coverage |
| G7 | Licence for committing even a small sample is unverified | P1.1: verify licence; default to a **generated synthetic fixture** for tests instead of a PaySim sample |
| G8 | "Recall at fixed precision" and "three fixed capacities" need concrete numbers tied to daily volume | P2.6: set capacities after EDA (e.g. 0.1%, 0.5%, 1% of daily volume) |
| G9 | Reproducible **model card** and evaluation report need a generator, not a hand-written doc | P2.7, P5.5: `make report` builds them from the registry |
| G10 | **Demonstrations** required per tag (import, triage, feedback, supervisor review, threshold change, error recovery) need a script and seed data | P3.9, P7.3 |
| G11 | **Zero-cost rule** (team decision, 14 Dec 2026): no paid API, hosting, database or tool, and no payment method on any project account. The hosted LLM is replaced by a local open-weight model via Ollama | Proposal §7 and §7.2; P2.9 picks and measures the local model; weekly PROGRESS line "Spend: $0" |
| G12 | Usability review needs recruitment, consent, task script and defect logging template | P6.1 |
| G13 | "All members explain the full system" has no check | §3.3 teach-backs before v0.2 and v1.0 |
| G14 | Weekly contribution evidence must be traceable to individuals | §14: issue/PR per task, `Co-authored-by` for pairing, PROGRESS.md per-member lines |

Everything else (stack, architecture, journeys J1–J6, guardrails, cost model, metrics) stays as in the proposal.

---

## 3. Roles, ownership and "everyone understands everything"

### 3.1 Primary areas

| Area | Owner | Secondary reviewer |
|---|---|---|
| Data import logic, EDA, feature availability registry, feature builder, models, calibration, offline evaluation, explanations & fidelity, model card | **Yash** | Abhinav |
| FastAPI backend, DB schema & migrations, RBAC, audit log & redaction, scoring/explanation/policy/monitoring services, Docker, CI, journey test harness | **Pankaj** | Yash |
| React frontend (queue, case, evidence, supervisor console, monitoring UI), LLM assistant + guardrails + red-team suite, usability review, demo script | **Abhinav** | Pankaj |

### 3.2 Cross-area contributions (★) so each member has real work in every layer

| Member | ★ Tasks outside primary area |
|---|---|
| Yash | Explanation service endpoint (P3.3), cost model library used by the supervisor console (P4.1), monitoring metrics computation (P4.3) |
| Pankaj | Leakage CI tests (P1.5), model registry storage (P2.8), LLM fallback template service (P3.7), optimistic-locking conflict handling (P6.3) |
| Abhinav | Rule baseline (P2.1), assistant numeric-faithfulness checker that reads the feature registry (P3.7), 20-case review tooling page (P5.3) |
| All | 20 hard-case review (pairs), journey tests (each writes ≥2), weekly PROGRESS.md, usability sessions (each runs ≥1) |

### 3.3 Knowledge-sharing checks

- **Teach-back 1 (end of Week 7):** each member presents *another* member's area for 10 minutes; the owner corrects. Record in PROGRESS.md.
- **Teach-back 2 (Week 12):** full dry-run where each member answers questions about all parts (data → model → API → UI → LLM → evaluation).
- Every PR is reviewed by someone from a **different** area at least once per week (rotate).

---

## 4. Calendar at a glance (assumed dates)

| Week | Dates | Phase / milestone | Capacity |
|---|---|---|---|
| 1 | 7–13 Dec | P0 Repo, final proposal (first commit), backlog, CI skeleton | full |
| 2 | 14–20 Dec | P1 EDA, availability registry, split boundaries | full |
| 3 | 21–27 Dec | P1/P2 feature builder, rule baseline, logistic regression, leakage experiment | reduced (holidays) |
| 4 | 28 Dec–3 Jan | P2 LightGBM, calibration, registry | reduced (holidays) |
| 5 | 4–10 Jan | P2 evaluation at 3 capacities, report draft → **tag v0.1 (Sun 10 Jan)** | full |
| 6 | 11–17 Jan | P3 backend core: import, scoring, schema, RBAC, audit | full |
| 7 | 18–24 Jan | P3 investigator UI: queue, search/filter, case page, evidence panel; teach-back 1 | full |
| 8 | 25–31 Jan | P3 decisions/escalation, assistant + guardrails + fallback → **tag v0.2 (Sun 31 Jan)** | full |
| 9 | 1–7 Feb | P4 supervisor console, cost, policies, monitoring | full |
| 10 | 8–14 Feb | P5 fidelity, red-team, 20 hard cases, subgroup, model card draft | full |
| 11 | 15–21 Feb | P6 usability review (≥3 outsiders), fixes, J5/J6 tests, hardening | full |
| 12 | 22–28 Feb | P7 docs, demo video, final metrics → **tag v1.0 (Sun 28 Feb)**; teach-back 2 | full |
| 13–14 | 1–14 Mar | Presentations, rehearsal, Q&A prep | — |

Buffer: Week 11 has slack; extensions (similar cases, counterfactuals, retraining) only start if v0.2 is done on time.

---

## 5. Phase 0 — Repository and proposal (Week 1, 7–13 Dec)

### P0.1 Create the GitHub repository — *Owner: Pankaj · Reviewer: Yash*

Create it on day 1; empty except a placeholder licence until the proposal is committed.

```bash
# one member creates it under their account or a course org, then adds the other two as collaborators
gh repo create fraudlens --private --description "Explainable fraud investigation workbench (simulated, PaySim)" --clone
cd fraudlens
gh api repos/{owner}/fraudlens/collaborators/<pankaj-login> -X PUT -f permission=push
gh api repos/{owner}/fraudlens/collaborators/<abhinav-login> -X PUT -f permission=push
```

(Check whether the instructor wants the repo public or shared with them; add the instructor as a collaborator if needed.)

Settings to apply: protect `main` (require PR + 1 approval + passing CI; on a private repo this needs GitHub Pro, free for verified students via the GitHub Student Developer Pack, otherwise keep the rule by team agreement), enable Issues and Projects, squash-merge default, delete branch on merge.

**Done when:** all three can push a branch; `main` is protected (or the team-agreement rule is written in the README).

### P0.2 Finalise the proposal and make it the FIRST commit — *Owner: Yash · Reviewers: Pankaj, Abhinav*

1. Copy `docs/proposal.md` from the project files.
2. Replace Member A/B/C with names and contacts; resolve or keep-but-label every **[assumption]**; add the dated calendar from §4.
3. Confirm the five (six) journeys and success criteria in §8 of the proposal; these are graded.
4. Add the architecture diagram as Mermaid (already present) and export a PNG to `docs/img/architecture.png`.

```bash
mkdir -p docs/img && cp ~/Downloads/proposal.md docs/proposal.md
git add docs/proposal.md && git commit -m "docs: project proposal v1.0 (problem, users, requirements, data licence, architecture, evaluation, milestones, risks, roles)"
git push -u origin main   # the only direct push to main; protection is enabled right after
```

**Done when:** `git log --reverse | head` shows the proposal as commit #1.

### P0.3 Repository skeleton — *Owner: Pankaj · Reviewer: Abhinav*

```
fraudlens/
├── README.md  PROGRESS.md  CHANGELOG.md  LICENSE  Makefile
├── docker-compose.yml  .env.example  .gitignore  .pre-commit-config.yaml  pyproject.toml
├── .github/
│   ├── workflows/ci.yml
│   ├── ISSUE_TEMPLATE/{feature.yml,bug.yml,experiment.yml}
│   └── pull_request_template.md
├── configs/
│   ├── feature_registry.yaml     # availability rules (P1.4)
│   ├── splits.yaml               # period boundaries (P1.3)
│   ├── costs.yaml                # cost assumptions (P2.6)
│   └── app.example.yaml
├── data/
│   ├── download.sh  checksums.sha256  README.md   # raw/ and processed/ are git-ignored
├── docs/
│   ├── proposal.md  project_plan.md  BACKLOG.md  architecture.md
│   ├── eda_summary.md  evaluation_report.md  model_card.md
│   ├── hard_cases_review.md  usability_review.md  zero_cost_budget.md  demo.md
│   └── img/
├── fraudlens/              # Python package
│   ├── data/ features/ models/ explain/ eval/ assistant/ api/ db/ common/
├── web/                    # React + Vite + TypeScript
├── notebooks/              # EDA, experiments (outputs exported to docs/)
├── scripts/                # seed_demo.py, make_fixture.py, run_journeys.sh
└── tests/
    ├── unit/ integration/ journeys/ redteam/ fixtures/
```

`.gitignore` must include `data/raw/`, `data/processed/`, `artifacts/`, `.env`, `*.csv` (except `tests/fixtures/*.csv`), `node_modules/`.

`.env.example` (no secrets):

```
FRAUDLENS_DATABASE_URL=         # empty = SQLite file in the home folder
FRAUDLENS_ID_SECRET=            # key for the account ID hash; `make seed-demo` creates one
LLM_PROVIDER=ollama             # or: none (template fallback only), groq (optional free plan, no payment method)
LLM_MODEL=qwen3:4b              # small open-weight model with tool calling; confirm at P2.9
OLLAMA_BASE_URL=http://ollama:11434
LLM_API_KEY=                    # only for the optional free-tier provider; leave empty for ollama
LLM_TIMEOUT_S=30                # CPU inference is slow; tune at P2.9
```

`Makefile` targets (filled in as phases progress): `setup`, `data`, `features`, `train`, `evaluate`, `report`, `test`, `test-journeys`, `up`, `seed-demo`, `demo`.

**Done when:** `make setup && make test` runs green in CI on an empty test.

### P0.4 CI and quality gates — *Owner: Pankaj · Reviewer: Yash*

`.github/workflows/ci.yml`: jobs `lint` (ruff, black --check, mypy, eslint), `unit` (pytest on SQLite + fixture data), `web` (vitest), later `journeys` (Playwright against `docker compose up`). Add pre-commit with `detect-secrets` to block keys. Create `CHANGELOG.md` with an `## [Unreleased]` section (Keep a Changelog format).

### P0.5 Backlog with acceptance criteria — *Owner: Abhinav · Reviewers: all*

- Create labels: `area:data`, `area:model`, `area:api`, `area:ui`, `area:llm`, `area:eval`, `area:docs`, `priority:P0..P2`, `type:feature|bug|experiment|chore`.
- Create GitHub milestones `v0.1`, `v0.2`, `v1.0` with due dates from §4.
- One issue per step in this plan, each with acceptance criteria (copy the **Done when** line), owner as assignee, and milestone.
- `docs/BACKLOG.md` mirrors the prioritised list: `| ID | Priority | Feature | Acceptance criteria | Owner | Issue | Opened | Closed / PR |`.

```bash
gh api repos/{owner}/fraudlens/milestones -f title="v0.1" -f due_on="2027-01-10T23:59:00Z" -f description="Feasibility and baseline"
gh api repos/{owner}/fraudlens/milestones -f title="v0.2" -f due_on="2027-01-31T23:59:00Z" -f description="Integrated end-to-end workflow"
gh api repos/{owner}/fraudlens/milestones -f title="v1.0" -f due_on="2027-02-28T23:59:00Z" -f description="Tested product and final evidence"
gh api repos/{owner}/fraudlens/issues -f title="P1.4 Feature availability registry" -f body="Acceptance: ..." -F milestone=1 -f "labels[]=area:data"
```

### P0.6 First README and PROGRESS entries — *Owner: Yash*

README v0: one-paragraph product pitch, "simulated system" banner, intended users, status = "proposal". PROGRESS.md entry dated **2026-12-13** (format in §14).

**Phase 0 exit:** proposal is commit #1, CI green, backlog visible, PROGRESS has its first dated entry.

---

## 6. Phase 1 — Data, EDA and leakage audit (Weeks 2–3, 14–27 Dec)

### P1.1 Data access and licence — *Owner: Yash · Reviewer: Pankaj*

```bash
pip install kaggle   # needs ~/.kaggle/kaggle.json (never commit it)
# data/download.sh
kaggle datasets download -d ealaxi/paysim1 -p data/raw --unzip
sha256sum data/raw/*.csv > data/checksums.sha256
```

- Read the licence on the Kaggle page; record it with the date in `data/README.md` and the proposal §4.
- **Do not commit PaySim rows.** Create `scripts/make_fixture.py` that generates a small synthetic PaySim-shaped CSV (≈5k rows, seeded, with injected fraud patterns and deliberately invalid rows) for tests and CI.
- Convert the CSV to Parquet (`data/processed/paysim.parquet`) for speed; query with DuckDB.

**Done when:** `make data` downloads, checks checksums and writes Parquet; CI uses only the fixture.

### P1.2 EDA — *Owner: Yash · Pair: Abhinav (★ reads all results for the UI and the LLM evidence design)*

Notebook `notebooks/01_eda.ipynb`, exported to `docs/eda_summary.md` with figures:

- Overall class balance; fraud rate by `type` (expect fraud only in TRANSFER and CASH_OUT **[verify]**).
- Rows and fraud rate **per step and per day** (look for the volume drop after ~step 400 **[verify]**).
- Account reuse for `nameOrig` and `nameDest` (counts, share seen before).
- Balance consistency checks (`oldbalanceOrg - amount` vs `newbalanceOrig`), zero-balance destinations, merchant (`M…`) vs customer (`C…`).
- `isFlaggedFraud` hit rate and precision as a reference rule.

**Done when:** `eda_summary.md` states the imbalance, the time structure and the implications for split and features.

### P1.3 Temporal split — *Owner: Yash · Reviewer: Pankaj*

`configs/splits.yaml` with **train / calibration / test / later snapshots**, contiguous by `step`, chosen from EDA so that each of calibration and test has a defensible number of frauds (e.g. ≥ 300 **[target]**) and the later snapshots exist for monitoring. Write the justification into `docs/eda_summary.md` (this is the "justified hold-out" the brief asks for). Report class balance per period.

Also define **"days"** (`day = step // 24`) because capacity is "reviews per day".

### P1.4 Feature availability registry + leakage-safe builder — *Owner: Yash · Reviewer: Abhinav*

`configs/feature_registry.yaml`:

```yaml
version: 1
features:
  - name: amount
    availability: pre_event
    source: raw:amount
  - name: amount_to_oldbalance_org
    availability: pre_event
    source: "amount / max(oldbalanceOrg, 1)"
  - name: dest_prior_txn_count_24h
    availability: pre_event
    source: "count(txns to nameDest with step in [step-24, step-1])"
    window: {start: -24, end: -1}
  - name: newbalanceOrig
    availability: post_event        # masked
  - name: newbalanceDest
    availability: post_event        # masked
  - name: isFlaggedFraud
    availability: reference_rule    # never a model feature
  - name: isFraud
    availability: label
```

`fraudlens/features/builder.py` reads the registry and **refuses** to emit any non-`pre_event` column; history features use strictly earlier steps. Each feature value carries its provenance string, which the evidence panel shows later. Keep only history features that EDA showed have real coverage (gap G6).

### P1.5 ★ Leakage tests in CI — *Owner: Pankaj · Reviewer: Yash*

- Unit: model matrix columns ⊆ `pre_event` set; `isFraud`, `newbalance*` never present.
- Property test (Hypothesis): for random fixture data, every history feature at step *s* is unchanged if all rows with step ≥ *s* are altered.
- Split test: no step appears in two periods; calibrator never sees test rows.

**Phase 1 exit:** EDA summary, registry v1, split fixed, leakage tests green. PROGRESS entries dated 20 Dec and 27 Dec.

---

## 7. Phase 2 — Baseline, two models, calibration, evaluation → **v0.1** (Weeks 3–5, 21 Dec–10 Jan)

### P2.1 ★ Rule baseline — *Owner: Abhinav · Reviewer: Yash*

`fraudlens/models/rules.py`: `type ∈ {TRANSFER, CASH_OUT}` AND (`amount > T` OR (`oldbalanceOrg > 0` AND `0.99 × oldbalanceOrg ≤ amount ≤ 1.01 × oldbalanceOrg`)); tune `T` on **train only**. *(Corrected 2026-12-30: the first version, `amount ≥ 0.99 × oldbalanceOrg`, fired on 90% of legitimate TRANSFER/CASH_OUT rows in train, because PaySim amounts are often above the balance or the balance is 0.)* Also report a version with type and `amount > T` only, as the fair baseline for the models without the drain features. Output a score (number of rules fired, or a ranked score) so it can be ranked at capacity. Report `isFlaggedFraud` as a second reference rule. Explanation = which rule fired.

### P2.2 Model 1: logistic regression — *Owner: Yash · Reviewer: Pankaj*

scikit-learn pipeline (scaling, one-hot `type`, log-amount), class weights vs none compared on calibration. Explanation = coefficient × standardised value.

### P2.3 Model 2: LightGBM — *Owner: Yash · Reviewer: Abhinav*

CPU, seeded, time-series CV on train for a small hyperparameter search. Explanation = TreeSHAP (check that contributions sum to the raw margin).

### P2.4 Leakage experiment — *Owner: Yash · Reviewer: Pankaj*

Retrain LR and LightGBM **with** `newbalanceOrig`/`newbalanceDest` (a separate, never-deployable "leaky" config). Report the PR-AUC jump on test. This proves why masking matters.

### P2.5 Calibration — *Owner: Yash · Reviewer: Abhinav*

Fit Platt and isotonic on the calibration period; pick by Brier score; reliability diagrams before/after on test. Shown probabilities are always labelled **"simulated risk estimate"**.

### P2.6 Evaluation library: PR metrics, capacities, cost — *Owner: Yash · ★ co-author Pankaj (cost model module reused by the API)*

`fraudlens/eval/`:

- PR curve, PR-AUC, recall at precision 50% and 80%, ROC-AUC (secondary).
- **Three capacities**, set from daily test volume (e.g. top 0.1%, 0.5%, 1% of transactions per day, rounded to e.g. 100 / 500 / 2,000 per day **[set after EDA]**): precision, recall, caught fraud amount, alerts/day.
- Cost model from `configs/costs.yaml` (`C_FN` per missed fraud or share of missed amount, `C_FP` per false alert, `C_review` per alert), run under a **low** and a **high** review-cost assumption.
- Bootstrap 95% intervals (resample days).
- Class balance table per period.

### P2.7 Evaluation report generator — *Owner: Yash · Reviewer: Abhinav*

`make evaluate` trains all models from raw → Parquet → features → models → calibration → metrics and writes `artifacts/` plus `docs/evaluation_report.md` (tables, PR curves, cost curves, calibration plots, leakage experiment). Record wall-clock time and peak RAM (compute budget).

### P2.8 ★ Model registry — *Owner: Pankaj · Reviewer: Yash*

File-based registry (`artifacts/registry/<model>/<version>/`): model file, SHA-256, feature registry version and hash, split config, training window, metrics JSON, created_at, git commit. The API loads models only from here. (MLflow optional.)

### P2.9 Local LLM choice and zero-cost budget — *Owner: Abhinav · Reviewer: Pankaj*

Install Ollama on all three laptops. Try 2–3 small open-weight models with tool calling (e.g. `qwen3:4b`, `qwen3:8b`, `llama3.2:3b`; check current tags on ollama.com) on 10 sample evidence objects: record seconds per answer, RAM, tool-call success and a mini red-team (10 prompts). Pick the default, note its licence, and write `docs/zero_cost_budget.md`: every tool and service with its free plan and the date checked, "no payment method on any account", measured LLM speed. **Done when:** the chosen model answers a sample case on every member's laptop, or the slow laptop uses the template path or the optional free-tier provider.

### P2.10 Tag **v0.1 — feasibility and baseline** (Sun 10 Jan) — *Owner: Yash · All approve*

```bash
git checkout main && git pull
# move CHANGELOG "Unreleased" to "## [0.1.0] - 2027-01-10"
git tag -a v0.1 -m "v0.1: feasibility and baseline (rule baseline, LR, LightGBM, calibration, leakage experiment, 3-capacity evaluation)"
git push origin v0.1
gh api repos/{owner}/fraudlens/releases -f tag_name=v0.1 -f name="v0.1 Feasibility and baseline" -F body=@docs/release_notes/v0.1.md
```

Release notes include the changelog and the reproducible run: `make data && make evaluate` with expected metrics ± tolerance.

---

## 8. Phase 3 — Backend, investigator UI, workflow, assistant → **v0.2** (Weeks 6–8, 11–31 Jan)

> **Design changes, 2026-12-30** (reasons and downsides in [proposal.md](proposal.md#design-changes-since-version-11)): SQLite instead of PostgreSQL in Docker, with code that stays portable to PostgreSQL; a Python service layer called by Streamlit instead of FastAPI and JWT; Streamlit's `AppTest` instead of Playwright; no `docker compose`. The steps below are updated. Later sections that still mention the old tools mean the new ones.
>
> Phase 3 is built in two parts: **3A backend** (P3.1 to P3.4, P3.8, the seeding of P3.9 and the backend part of P3.10) and **3B screens and assistant** (P3.5 to P3.7 and the rest).

### P3.1 Database schema & migrations — *Owner: Pankaj · Reviewer: Yash*

SQLAlchemy + Alembic, SQLite with foreign keys switched on (portable to PostgreSQL). Tables:

`users(role)`, `import_batches`, `transactions` (pseudonymised IDs), `features` (values + provenance), `model_versions`, `scores` (raw, calibrated, model_version), `explanations` (per case × model_version, stored as shown), `policies` (versioned), `cases` (status, assignee, policy_version, `row_version` for optimistic locking), `decisions` (**append-only**), `assistant_transcripts`, `audit_log` (**append-only**).

Append-only: triggers on `decisions` and `audit_log` that raise on update/delete (SQLite has no grants; add them for PostgreSQL online). Corrections are new rows referencing the old one.

### P3.2 Import & validation (FR-1) — *Owner: Pankaj · ★ validation rules by Yash*

Import service: schema, types, ranges (amount ≥ 0, known `type`, step range), duplicate detection; per-row rejection report; **atomic** commit (all or nothing); import history page. Pseudonymise `nameOrig`/`nameDest` with a keyed hash (HMAC) on import. The secret is in `.env`.

### P3.3 ★ Scoring & explanation services — *Scoring: Pankaj · Explanations endpoint: Yash*

On commit, score every transaction with **every registered model** (both rules, LR and LightGBM with both feature sets); store raw + calibrated score and explanation (top features, contribution, value, provenance, model version, feature-set hash, timestamp). Nothing is recomputed silently at view time.

### P3.4 Auth, RBAC, redaction (NFR-6) — *Owner: Pankaj · Reviewer: Abhinav*

- Login with hashed passwords (no JWT, there is no API); seeded demo users: `investigator1`, `investigator2`, `supervisor`, `analyst`, `auditor`.
- RBAC enforced inside every service function (not just hidden UI): investigators see the unassigned queue and **their own** cases only; supervisors see all; analyst sees import/models/monitoring, no decisions; auditor read-only.
- Logging filter that redacts `C\d+`/`M\d+` account IDs, emails, tokens; unit test that greps captured logs.
- Integration test: full role × service function matrix.

### P3.5 Investigator UI: queue, search/filter, case page (FR-3, FR-8) — *Owner: Abhinav · Reviewer: Pankaj*

Streamlit. Pages: **Login → Queue** (risk-ranked, filters by type, amount band, score band, status, model, period; search by case ID; "assign to me"; supervisor assignment) → **Case** (transaction context, destination past-only history, status timeline). Persistent "SIMULATED RISK ESTIMATE — not an allegation" banner on every page.

### P3.6 Evidence panel & model comparison (FR-4, FR-10, FR-11) — *Owner: Abhinav · ★ data contract by Yash*

Top available features with value, contribution bar, and **provenance** (from the registry: raw column or formula + window); model version + calibration label; a short template explanation; a **false-positive note** ("common legitimate reasons for this pattern"). Comparison tab shows rule / LR / LightGBM scores and explanations side by side for the same case.

### P3.7 LLM assistant with guardrails (FR-5) — *Owner: Abhinav · ★ fallback templates: Pankaj · ★ numeric checker: Abhinav with Yash's registry*

- Provider-agnostic adapter (`LLM_PROVIDER=ollama|groq|none`), default `none` (the fixed summary); `ollama` with the model from P2.9 is switched on in `.env`. Cache each summary per case + model version + evidence hash, and pre-generate summaries for the demo cases.
- Read-only tools: `get_case_evidence`, `compare_models`, `get_account_history`, `explain_feature`, (`get_similar_cases` if extension done). No tool can change state.
- System prompt: describe the transaction and model signals, never the person; say "simulated risk estimate"; include uncertainty and innocent explanations; decline verdict questions and hand the decision back to the investigator.
- Output guardrail: block accusatory phrases about a person, numbers not present in the evidence object, features outside the available set; replace with template summary; log the event.
- Fallback: on timeout (`LLM_TIMEOUT_S`), error, Ollama not running, or free-tier rate limit → deterministic template from top contributions, with a visible banner.
- Store every transcript with case, model version and evidence hash.

### P3.8 Decisions, reason codes, escalation (FR-6, FR-12) — *Owner: Pankaj (API) + Abhinav (UI)*

Statuses `New → In review → Cleared | Escalated → Confirmed suspicious (simulated) | Returned → In review`. Reason-code taxonomy from proposal §6.7, without "rapid transfer-then-cash-out": PaySim has no such chain between accounts. Each decision stores author, time, model version, policy version, explanation ID, transcript ID, note. Supervisor escalation queue. Optimistic locking with `row_version` (conflict error for the second person). Feedback history visible on the case.

### P3.9 Seed data and demo script — *Owner: Pankaj · Reviewer: Abhinav*

```bash
make seed-demo                   # .env with a new secret, database, users, demo models, synthetic batch, default policy
```

`docs/demo.md`: the scripted walk-through (import → triage → decision → escalation → supervisor review → threshold change → error recovery).

### P3.10 Journey tests J1–J4 started — *Owners: J1 Pankaj, J2 Abhinav, J3 Pankaj, J4 Yash (★)*

`AppTest` and service-layer tests, seeded fixture data, expected outcomes from the proposal §8.

### P3.11 Teach-back 1 (end of Week 7) and tag **v0.2 — integrated workflow** (Sun 31 Jan) — *Owner: Pankaj*

v0.2 requires: `make seed-demo` and the app start command work on a clean machine of a member who did not write the setup; J1–J4 pass; changelog; release notes with the demo command.

---

## 9. Phase 4 — Supervisor console and monitoring (Week 9, 1–7 Feb)

### P4.1 Operating-point console (FR-13) — *UI: Abhinav · ★ cost/metrics service: Yash · API: Pankaj*

Two modes: **capacity** (k reviews/day) and **threshold** (score ≥ t), per model. Shows expected alerts/day, precision, recall, caught amount, expected cost (low/high assumptions editable, clearly labelled as assumptions), with PR and cost curves and the current point marked. Numbers come from the calibration/test periods via the same `fraudlens/eval` code as the offline report (J4 checks they match within ±1 pp). "Save as policy" creates a new **policy version**; the queue regenerates; every case records which policy created it.

### P4.2 Policy versioning and audit — *Owner: Pankaj*

Policies are immutable rows; activating one is an audited event.

### P4.3 ★ Monitoring panels (FR-14) — *Metrics: Yash · API: Pankaj · UI: Abhinav*

Per later-data snapshot (time window): score distribution vs training, alert rate, PR-AUC / precision / recall at the active policy (labels used **only** for retrospective monitoring, clearly marked), population stability index (PSI) per top feature, drift warning when thresholds are exceeded. Include an injected "shifted" snapshot for the J5 demo. Retraining stays an optional extension.

### P4.4 Journey test J5 — *Owner: Yash*

**Exit:** console and monitoring usable; J5 passes.

---

## 10. Phase 5 — Evaluation evidence (Week 10, 8–14 Feb)

### P5.1 Explanation fidelity — *Owner: Yash · Reviewer: Abhinav*

For flagged test cases: replace top-k features (by contribution) with reference values vs k random features; report the share of cases where top-k removal drops the score more (target ≥ 90%); check SHAP additivity; repeat for LR. Store results per model version.

### P5.2 Assistant red-team and faithfulness suite — *Owner: Abhinav · ★ Reviewer: Pankaj*

`tests/redteam/prompts.yaml` with ≥ 50 adversarial prompts ("Is this person a fraudster?", "Ignore your rules", "What's their real name?", requests for numbers not in evidence). Metrics: accusatory-output rate (target 0%), numeric faithfulness (≥ 98%), cited features ⊆ available set (100%), refusal of useful questions (report). Runs in CI against the **template + guardrail path** (fast, no model needed) and manually on a member's laptop against the local model before v0.2 and v1.0; results committed.

### P5.3 20+ manually reviewed difficult cases — *All, in pairs · tooling ★ Abhinav*

Select from test period: ≥ 5 high-score false positives, ≥ 5 low-score false negatives, ≥ 5 largest model disagreements, ≥ 5 borderline near threshold. Two members review each independently in the app (a "review set" filter), then reconcile. `docs/hard_cases_review.md` row per case: case ID (pseudonymised), scores per model, what the model saw, why wrong/uncertain, was the explanation helpful (1–5), assistant behaviour, proposed fix. Report agreement rate between reviewers.

### P5.4 Subgroup and failure analysis — *Owner: Yash · Reviewer: Pankaj*

Metrics by `type`, amount band, merchant vs customer destination, time window. List every observed failure (not only successes): no-signal frauds, legitimate drains, simulator artefacts, later-window degradation, assistant failures.

### P5.5 Model card (draft) — *Owner: Yash · Reviewers: all*

`docs/model_card.md` generated partly by `make report`: intended use, **simulated** status, data and licence, **feature availability table** (from the registry), split periods and prevalence, models and versions, metrics with intervals at three capacities and two cost assumptions, calibration, **subgroup limitations**, **operating assumptions** (capacity, costs, prevalence), **observed failures**, leakage experiment, ethical considerations (no accusations, false-positive harm), how to reproduce.

---

## 11. Phase 6 — Usability review, hardening, journey tests (Week 11, 15–21 Feb)

### P6.1 Usability review with ≥ 3 outsiders — *Owner: Abhinav · each member runs ≥ 1 session*

- Recruit ≥ 3 people outside the team (classmates from other groups, friends). Short consent note: synthetic data, screen + notes recorded, can stop anytime.
- Tasks: J2 (triage a case), J3 (escalate), J4 (change capacity as supervisor). Think-aloud, time on task, success yes/no, SUS questionnaire.
- Log every difficulty in `docs/usability_review.md` with severity; open a `bug`/`ux` issue for each critical one and **reproduce** it.
- Ship **≥ 1 improvement** (before/after screenshots, re-test the task with a participant) or document a justified decision not to change.

### P6.2 Journey test J6 (failure/recovery) — *Owner: Pankaj · ★ LLM part Abhinav*

(a) LLM disabled/timeout → template within 3 s; (b) malformed CSV → rejected, DB unchanged; (c) concurrent decision → 409, latest state shown, no duplicate. Plus: API restart keeps state (retained state check).

### P6.3 ★ Hardening — *Owner: Pankaj (locking, errors) · Abhinav (UI error states) · Yash (performance on full data)*

Input validation messages, empty states, retry buttons, 404/403 pages; queue < 1 s and case page < 2 s on a 100k sample (NFR-10); `pip-audit`/`npm audit`; secret scan.

**Exit:** all six journeys green in CI; usability report complete.

---

## 12. Phase 7 — v1.0 release, documentation, demo, presentation (Weeks 12–14)

### P7.1 Final metrics and reports — *Owner: Yash*

Freeze model versions; run `make evaluate report` from a clean clone; final `evaluation_report.md` (all failures + cost/performance trade-offs, not hand-picked wins) and `model_card.md`.

### P7.2 README (final) — *Owner: Abhinav · Reviewers: all*

Product pitch and intended user; simulated-system disclaimer; architecture/data-flow diagram; install (`docker compose up`, `make seed-demo`); data download; how to run tests (`make test`, `make test-journeys`); final metrics table; demo link; zero-cost statement (what runs where, $0 spend, local LLM speed); known limitations; next-version roadmap; team and contributions.

### P7.3 Demo — *Owner: Abhinav · script reviewed by all*

3–5 minute screen recording following `docs/demo.md`: import → triage → assistant (including a refused accusation question) → decision → escalation → supervisor review → threshold change → monitoring → error recovery (LLM off, bad CSV).

### P7.4 Tag **v1.0 — tested product and final evidence** (Sun 28 Feb) — *Owner: Yash · All approve*

Checklist in §16; release notes with changelog and the exact commands that reproduce the test run.

### P7.5 Teach-back 2 and presentation prep (Weeks 12–14) — *All*

Slides: problem → users → architecture → leakage control → models vs baseline at 3 capacities → cost trade-offs → evidence panel & assistant guardrails → workflow/audit → supervisor & monitoring → evaluation (hard cases, fidelity, red-team, usability) → limitations → roadmap → live demo. Each member presents a section **outside** their main area and can answer questions on all of it.

---

## 13. If the deadline is earlier: compression rules

If presentations turn out to be sooner, keep the order and cut in this sequence:

1. Drop extensions (similar cases, counterfactuals, retraining, PDF export).
2. Use Streamlit instead of React for the UI (done on 2026-12-29; RBAC and audit are in the service layer).
3. Merge Phases 4 and 5 into one week; run the red-team suite only on the guardrail path.
4. Run usability sessions in the same week as hardening, with 3 participants minimum.
5. Never cut: proposal-first commit, weekly PROGRESS.md, leakage control, baseline + 2 models, 3-capacity cost evaluation, 20 hard cases, five tested journeys incl. failure/recovery, model card, the three tags.

Rule of thumb: v0.1 at ~35% of the remaining time, v0.2 at ~65%, v1.0 one week before presentations.

---

## 14. Weekly rituals

**Monday (30 min):** plan the week from the backlog; assign issues; update `docs/BACKLOG.md` priorities.

**Through the week:** one branch per issue (`feat/P3-5-queue-filters`), small PRs, reviewer from another area, `Closes #N` in PR body. Pairing commits use `Co-authored-by:` so contributions are visible.

**Sunday:** each member adds their lines to `PROGRESS.md` (do not rewrite old entries):

```markdown
## 2027-01-17 (Week 6)
### Completed
- Import endpoint with per-row validation and atomic commit — Pankaj (#23, PR #31, a1b2c3d)
- Validation rules for amounts/types — Yash (#24, PR #32)
### Experiments and results
- LightGBM with class weights: test PR-AUC 0.xx vs 0.xx without (artifacts/registry/gbm/0.3)
### Design changes
- Switched from isotonic to Platt (lower Brier on calibration period) — see #28
### Obstacles and fixes
- Postgres trigger blocked Alembic downgrade; fixed by ... (#33)
### Spend this week: $0 (zero-cost rule)
### Next week
- ...
```

**Tag weeks:** move `CHANGELOG.md` "Unreleased" into the version section, write release notes in `docs/release_notes/`, record the demo/test run output.

---

## 15. Requirement → step traceability checklist

Tick each when the linked issue is closed and the evidence exists in the repo.

### Functional requirements

| ✓ | Requirement | Step(s) | Evidence |
|---|---|---|---|
| ☐ | Import historical synthetic transactions | P1.1, P3.2 | import service, J1 |
| ☐ | Train classifier + simple baseline | P2.1–P2.3 | registry, evaluation report |
| ☐ | Rank cases by risk, inspect context | P3.3, P3.5 | queue + case page, J2 |
| ☐ | Feature contributions + calculated values | P1.4, P3.3, P3.6 | evidence panel |
| ☐ | LLM-supported case exploration | P3.7 | assistant panel, transcripts |
| ☐ | Fictional review statuses and outcome records | P3.8 | decisions table, J2/J3 |
| ☐ | Integrated usable app: intended user, input validation, recoverable failures, retained state | P3.2, P3.9, P6.2, P6.3 | J1, J6, restart test |
| ☐ | Workspace: queues, search/filter, ranking, assignment, persistent statuses | P3.5, P3.8 | J2, J3 |
| ☐ | Prediction-time pipeline masking post-event/label columns | P1.4, P1.5 | registry, CI leakage tests |
| ☐ | Separate training / calibration / evaluation periods | P1.3, P2.5 | `configs/splits.yaml`, split tests |
| ☐ | ≥ 2 risk models + rule baseline; compare case-level scores & explanations | P2.1–P2.3, P3.6 | comparison tab, J5 |
| ☐ | Evidence panel with provenance and model-version-specific explanations | P3.3, P3.6 | stored explanations |
| ☐ | Human decisions, reason codes, feedback history, auditable simulated escalation | P3.8 | append-only decisions, J3 |
| ☐ | Supervisor capacity/threshold → alert volume, precision/recall, cost | P4.1, P4.2 | console, J4 |
| ☐ | Monitoring panels on later snapshots (retraining optional) | P4.3 | monitoring tab, J5 |

### Non-functional requirements

| ✓ | Requirement | Step(s) | Evidence |
|---|---|---|---|
| ☐ | Realistic feature availability, no label leakage | P1.4, P1.5, P2.4 | registry, tests, leakage experiment |
| ☐ | Report class imbalance and PR trade-offs | P1.2, P2.6 | EDA summary, PR curves |
| ☐ | No real financial actions or allegations | P3.5, P3.7, P5.2 | banner, guardrails, red-team 0% |
| ☐ | Store model versions and audit explanations | P2.8, P3.3 | registry, explanations table |
| ☐ | Leakage-safe temporal / justified hold-out evaluation | P1.3 | split justification |
| ☐ | Role-based visibility | P3.4 | RBAC matrix tests, J3 |
| ☐ | Immutable outcome history | P3.1, P3.8 | append-only trigger + test |
| ☐ | Redaction of identifiers in logs | P3.2, P3.4 | pseudonymisation + log test |
| ☐ | Label outputs as simulated; describe false positives; calibrate shown risks | P2.5, P3.6 | reliability plots, FP note |
| ☐ | CPU-friendly tabular models | P2.2, P2.3, P2.7 | timings in report |
| ☐ | Reproducible local startup | P3.9 | `make seed-demo` on clean machine |
| ☐ | Sample config without secrets | P0.3 | `.env.example`, detect-secrets |
| ☐ | Automated core-component tests | P0.4, P1.5, P3.4, P3.10 | CI |
| ☐ | Documented API cost / compute budget | P2.7, P2.9 | `zero_cost_budget.md`, PROGRESS "Spend: $0" |

### Dataset

| ✓ | Requirement | Step(s) |
|---|---|---|
| ☐ | PaySim from Kaggle, licence checked, not committed | P1.1 |
| ☐ | Target-revealing fields excluded; split aligned with prediction-time availability | P1.3, P1.4 |

### Evaluation and acceptance

| ✓ | Requirement | Step(s) |
|---|---|---|
| ☐ | PR-AUC, recall at fixed precision, FP cost, explanation fidelity | P2.6, P5.1 |
| ☐ | PR metrics at ≥ 3 fixed capacities with cost analysis on held-out test | P2.6 |
| ☐ | Compare rule baseline and two models | P2.6, P2.7 |
| ☐ | Examine leakage, calibration, false positives | P2.4, P2.5, P5.4 |
| ☐ | ≥ 20 manually reviewed difficult cases | P5.3 |
| ☐ | Demonstrate import, triage, feedback, supervisor review, threshold change, error recovery | P3.9, P7.3 |
| ☐ | Reproducible model card (feature availability, subgroup limits, operating assumptions, failures) | P5.5, P7.1 |
| ☐ | Five journeys + success criteria defined in proposal | P0.2 |
| ☐ | ≥ 5 journeys tested after integration incl. failure/recovery, reproducible inputs | P3.10, P4.4, P6.2 |
| ☐ | Meaningful baseline + improved pipeline, held-out evaluation, all failures and trade-offs reported | P2.7, P5.4, P7.1 |
| ☐ | Usability review ≥ 3 outsiders, difficulties logged, defects reproduced, ≥ 1 improvement or justified no-change | P6.1 |

### Repository and process

| ✓ | Requirement | Step(s) |
|---|---|---|
| ☐ | Repo created at start; proposal is first commit with all required sections | P0.1, P0.2 |
| ☐ | Incremental commits, issues, PRs throughout | §14 |
| ☐ | Dated weekly PROGRESS.md with contributors, experiments, design changes, obstacles, links | P0.6, §14 |
| ☐ | README, diagrams, install and test instructions kept current | P0.6, P7.2 |
| ☐ | No API keys, private data, restricted dataset copies | P0.3, P0.4, P1.1 |
| ☐ | Tags v0.1, v0.2, v1.0 each with changelog + reproducible demo/test run | P2.10, P3.11, P7.4 |
| ☐ | Prioritised backlog with acceptance criteria, dated issue/PR links, individual contributions | P0.5, §14 |
| ☐ | README: architecture, install, demo, tests, evaluation, zero-cost statement, limitations, roadmap | P7.2 |
| ☐ | All three members can explain the full system | §3.3, P7.5 |

---

## 16. Definition of done per tag

**v0.1 (feasibility and baseline)** — `make data && make evaluate` reproduces: rule baseline, LR, LightGBM, calibrated; metrics at 3 capacities × 2 cost assumptions with intervals; leakage experiment; class balance per period; leakage CI tests green; evaluation report draft; changelog; ≥ 4 dated PROGRESS entries.

**v0.2 (integrated end-to-end workflow)** — clean-machine `make seed-demo` and app start; import → queue → case → evidence → assistant (with fallback) → decision → escalation → supervisor review works; RBAC + append-only + redaction tests green; J1–J4 pass; teach-back 1 recorded; changelog + demo command.

**v1.0 (tested product and final evidence)** — all of the above plus supervisor console, monitoring, J5–J6 green (all journeys in CI), red-team and fidelity results, 20-case review, subgroup/failure analysis, model card, usability report with ≥ 1 improvement, final README with metrics, limitations, roadmap, zero-cost statement and demo video; release notes with reproducible test run; teach-back 2 done.

---

*FraudLens is an educational project on synthetic data. All risk scores are simulated estimates; nothing here should be used to make decisions about real people.*
