<#
.SYNOPSIS
  Create the FraudLens backlog on GitHub: labels, milestones and one issue per plan step P1.1-P2.10.

.DESCRIPTION
  Plan step P0.5 (docs/project_plan.md). Run once, after `gh auth login`, from the repo root:

      .\scripts\github\create_backlog.ps1 -DryRun   # print every gh command, change nothing
      .\scripts\github\create_backlog.ps1           # create labels, milestones and issues

  Labels use --force, so re-running updates them instead of failing. Milestones and issues are NOT
  idempotent: re-running would try to create them again (milestones fail with "already_exists",
  issues would be duplicated). Use -Only labels|milestones|issues to run one part.

  Acceptance criteria come from docs/project_plan.md (the "Done when" lines and step descriptions).
#>
param(
    [switch]$DryRun,
    [ValidateSet("all", "labels", "milestones", "issues")][string]$Only = "all",
    [string]$Repo = "yashbedekar07/fraudlens",
    # GitHub logins; Abhinav's is not known yet. Leave empty to create his issues unassigned.
    [string]$Yash = "yashbedekar07",
    [string]$Pankaj = "pankajkumawat23",
    [string]$Abhinav = ""
)

$ErrorActionPreference = "Stop"

function Invoke-Gh([string[]]$GhArgs) {
    $shown = ($GhArgs | ForEach-Object { if ($_ -match '\s') { "`"$_`"" } else { $_ } }) -join " "
    if ($DryRun) { Write-Host "gh $shown"; return }
    & gh @GhArgs
    if ($LASTEXITCODE -ne 0) { throw "gh failed: gh $shown" }
}

# ---------------------------------------------------------------- labels
$labels = @(
    @{ n = "area:data";     c = "1d76db"; d = "Data import, EDA, features, splits" },
    @{ n = "area:model";    c = "0e8a16"; d = "Baseline, models, calibration, registry" },
    @{ n = "area:api";      c = "5319e7"; d = "FastAPI backend, DB, RBAC, audit" },
    @{ n = "area:ui";       c = "c5def5"; d = "Web frontend" },
    @{ n = "area:llm";      c = "f9d0c4"; d = "LLM assistant, guardrails, red-team" },
    @{ n = "area:eval";     c = "fbca04"; d = "Metrics, cost model, reports" },
    @{ n = "area:docs";     c = "bfdadc"; d = "Documentation and process" },
    @{ n = "priority:P0";   c = "b60205"; d = "Must have for the next tag" },
    @{ n = "priority:P1";   c = "d93f0b"; d = "Should have" },
    @{ n = "priority:P2";   c = "fef2c0"; d = "Nice to have / extension" },
    @{ n = "type:feature";    c = "a2eeef"; d = "New functionality" },
    @{ n = "type:bug";        c = "d73a4a"; d = "Something is broken" },
    @{ n = "type:experiment"; c = "c2e0c6"; d = "Analysis or experiment with reported results" },
    @{ n = "type:chore";      c = "ededed"; d = "Setup, maintenance, release" }
)

# ---------------------------------------------------------------- milestones
$milestones = @(
    @{ t = "v0.1"; due = "2027-01-10T23:59:00Z"; d = "Feasibility and baseline" },
    @{ t = "v0.2"; due = "2027-01-31T23:59:00Z"; d = "Integrated end-to-end workflow" },
    @{ t = "v1.0"; due = "2027-02-28T23:59:00Z"; d = "Tested product and final evidence" }
)

# ---------------------------------------------------------------- issues (P1.1-P2.10, milestone v0.1)
$issues = @(
    @{ id = "P1.1"; title = "Data access and licence"; owner = "Yash"; reviewer = "Pankaj"; prio = "P0"; area = "data"; type = "feature"; sec = "6"
       ac = @(
        "data/download.sh downloads ealaxi/paysim1 from Kaggle into data/raw (Kaggle token stays in ~/.kaggle, never committed)",
        "data/checksums.sha256 written on the first run and verified on later runs",
        "Licence read on the Kaggle page and recorded with the date in data/README.md and proposal section 4",
        "No PaySim rows committed; scripts/make_fixture.py generates a seeded ~5k-row synthetic fixture with injected fraud and invalid rows for tests and CI",
        "CSV converted to data/processed/paysim.parquet with explicit dtypes (DuckDB)")
       done = "``make data`` downloads, checks checksums and writes Parquet; CI uses only the fixture." },

    @{ id = "P1.2"; title = "EDA"; owner = "Yash"; reviewer = "Abhinav (pair)"; prio = "P0"; area = "data"; type = "experiment"; sec = "6"
       ac = @(
        "notebooks/01_eda.ipynb exported to docs/eda_summary.md with figures",
        "Overall class balance and fraud rate by type (check: fraud only in TRANSFER and CASH_OUT)",
        "Rows and fraud rate per step and per day (check the volume drop after ~step 400)",
        "Account reuse for nameOrig and nameDest (counts, share seen before)",
        "Balance consistency checks, zero-balance destinations, merchant (M) vs customer (C)",
        "isFlaggedFraud hit rate and precision as a reference rule")
       done = "eda_summary.md states the imbalance, the time structure and the implications for split and features." },

    @{ id = "P1.3"; title = "Temporal split"; owner = "Yash"; reviewer = "Pankaj"; prio = "P0"; area = "data"; type = "feature"; sec = "6"
       ac = @(
        "configs/splits.yaml with train / calibration / test / later snapshots, contiguous by step",
        "Boundaries chosen from EDA so calibration and test each have a defensible number of frauds (target >= 300) and later snapshots exist for monitoring",
        "Justification written into docs/eda_summary.md (the justified hold-out)",
        "Class balance reported per period",
        "day = step // 24 defined (capacity is reviews per day)")
       done = "splits.yaml committed with justification and per-period class balance." },

    @{ id = "P1.4"; title = "Feature availability registry and leakage-safe builder"; owner = "Yash"; reviewer = "Abhinav"; prio = "P0"; area = "data"; type = "feature"; sec = "6"
       ac = @(
        "configs/feature_registry.yaml: every column and derived feature with availability (pre_event, post_event, reference_rule, label), source and, for history features, window",
        "src/fraudlens/features/builder.py reads the registry and refuses to emit any non-pre_event column",
        "History features use strictly earlier steps only",
        "Each feature value carries its provenance string (shown later in the evidence panel)",
        "Only history features with real coverage in EDA are kept (gap G6)")
       done = "Builder produces a pre_event-only model matrix with provenance from the registry." },

    @{ id = "P1.5"; title = "Leakage tests in CI"; owner = "Pankaj"; reviewer = "Yash"; prio = "P0"; area = "data"; type = "feature"; sec = "6"
       ac = @(
        "Unit test: model matrix columns are a subset of the pre_event set; isFraud and newbalance* never present",
        "Property test (Hypothesis): every history feature at step s is unchanged if all rows with step >= s are altered",
        "Split test: no step appears in two periods; the calibrator never sees test rows",
        "Tests run in CI on the synthetic fixture")
       done = "Leakage tests green in CI (Phase 1 exit)." },

    @{ id = "P2.1"; title = "Rule baseline"; owner = "Abhinav"; reviewer = "Yash"; prio = "P0"; area = "model"; type = "feature"; sec = "7"
       ac = @(
        "src/fraudlens/models/rules.py: type in {TRANSFER, CASH_OUT} AND (amount > T OR amount >= 0.99 * oldbalanceOrg)",
        "T tuned on the train period only",
        "Outputs a score that can be ranked at a fixed capacity",
        "isFlaggedFraud reported as a second reference rule",
        "Explanation = which rule fired")
       done = "Rule baseline scores and explains every transaction and is evaluated alongside the models." },

    @{ id = "P2.2"; title = "Model 1: logistic regression"; owner = "Yash"; reviewer = "Pankaj"; prio = "P0"; area = "model"; type = "feature"; sec = "7"
       ac = @(
        "scikit-learn pipeline: scaling, one-hot type, log-amount",
        "Class weights vs no reweighting compared on the calibration period",
        "Explanation = coefficient x standardised value",
        "All randomness seeded")
       done = "LR trained on train, compared on calibration, explanations available per case." },

    @{ id = "P2.3"; title = "Model 2: LightGBM"; owner = "Yash"; reviewer = "Abhinav"; prio = "P0"; area = "model"; type = "feature"; sec = "7"
       ac = @(
        "CPU only, seeded",
        "Time-series cross-validation on train for a small hyperparameter search",
        "Explanation = TreeSHAP",
        "Test that SHAP contributions sum to the raw margin")
       done = "LightGBM trained with TreeSHAP explanations and passing the additivity test." },

    @{ id = "P2.4"; title = "Leakage experiment"; owner = "Yash"; reviewer = "Pankaj"; prio = "P0"; area = "eval"; type = "experiment"; sec = "7"
       ac = @(
        "Separate, never-deployable leaky config that adds newbalanceOrig and newbalanceDest",
        "LR and LightGBM retrained with it",
        "PR-AUC jump on the test period reported")
       done = "Leakage experiment results in the evaluation report." },

    @{ id = "P2.5"; title = "Calibration"; owner = "Yash"; reviewer = "Abhinav"; prio = "P0"; area = "model"; type = "feature"; sec = "7"
       ac = @(
        "Platt and isotonic fitted on the calibration period; chosen by Brier score",
        "Reliability diagrams before and after calibration on the test period",
        "Shown probabilities always labelled 'simulated risk estimate'")
       done = "Calibrated models with Brier scores and reliability diagrams in the report." },

    @{ id = "P2.6"; title = "Evaluation library: PR metrics, capacities, cost"; owner = "Yash"; reviewer = "Pankaj (co-author, cost model)"; prio = "P0"; area = "eval"; type = "feature"; sec = "7"
       ac = @(
        "src/fraudlens/eval/: PR curve, PR-AUC, recall at precision 50% and 80%, ROC-AUC as secondary",
        "Three capacities set from daily test volume (e.g. top 0.1%, 0.5%, 1% per day): precision, recall, caught fraud amount, alerts/day",
        "Cost model from configs/costs.yaml (C_FN, C_FP, C_review) under a low and a high review-cost assumption",
        "Bootstrap 95% intervals resampling days",
        "Class balance table per period")
       done = "Metrics at 3 capacities x 2 cost assumptions with intervals for every model." },

    @{ id = "P2.7"; title = "Evaluation report generator"; owner = "Yash"; reviewer = "Abhinav"; prio = "P0"; area = "eval"; type = "feature"; sec = "7"
       ac = @(
        "``make evaluate`` runs raw -> Parquet -> features -> models -> calibration -> metrics",
        "Writes artifacts/ and docs/evaluation_report.md (tables, PR curves, cost curves, calibration plots, leakage experiment)",
        "Records wall-clock time and peak RAM (compute budget)")
       done = "``make evaluate`` reproduces the evaluation report from raw data." },

    @{ id = "P2.8"; title = "Model registry"; owner = "Pankaj"; reviewer = "Yash"; prio = "P1"; area = "model"; type = "feature"; sec = "7"
       ac = @(
        "File-based registry artifacts/registry/<model>/<version>/",
        "Stores model file, SHA-256, feature registry version and hash, split config, training window, metrics JSON, created_at, git commit",
        "The API loads models only from the registry (MLflow optional)")
       done = "Every trained model version is registered with full metadata." },

    @{ id = "P2.9"; title = "Local LLM choice and zero-cost budget"; owner = "Abhinav"; reviewer = "Pankaj"; prio = "P1"; area = "llm"; type = "experiment"; sec = "7"
       ac = @(
        "Ollama installed on all three laptops",
        "2-3 small open-weight models with tool calling tried on 10 sample evidence objects: seconds per answer, RAM, tool-call success, 10-prompt mini red-team",
        "Default model picked and its licence noted",
        "docs/zero_cost_budget.md: every tool and service with its free plan and date checked, 'no payment method on any account', measured LLM speed")
       done = "The chosen model answers a sample case on every member's laptop, or the slow laptop uses the template path or the optional free-tier provider." },

    @{ id = "P2.10"; title = "Tag v0.1: feasibility and baseline"; owner = "Yash"; reviewer = "All approve"; prio = "P0"; area = "docs"; type = "chore"; sec = "7"
       ac = @(
        "CHANGELOG Unreleased moved to [0.1.0] - 2027-01-10",
        "Annotated tag v0.1 and GitHub release with docs/release_notes/v0.1.md",
        "Release notes include the reproducible run ``make data && make evaluate`` with expected metrics +/- tolerance",
        "v0.1 definition of done (plan section 16) met")
       done = "Tag v0.1 published on Sun 10 Jan 2027 with release notes." }
)

function Get-Login([string]$Name) {
    switch -Wildcard ($Name) {
        "Yash*"    { return $Yash }
        "Pankaj*"  { return $Pankaj }
        "Abhinav*" { return $Abhinav }
        default    { return "" }
    }
}

if ($Only -in "all", "labels") {
    foreach ($l in $labels) {
        Invoke-Gh @("label", "create", $l.n, "--color", $l.c, "--description", $l.d, "--force", "--repo", $Repo)
    }
}

if ($Only -in "all", "milestones") {
    foreach ($m in $milestones) {
        Invoke-Gh @("api", "repos/$Repo/milestones", "-f", "title=$($m.t)", "-f", "due_on=$($m.due)", "-f", "description=$($m.d)", "--silent")
    }
}

if ($Only -in "all", "issues") {
    $utf8 = New-Object System.Text.UTF8Encoding $false
    foreach ($i in $issues) {
        $criteria = ($i.ac | ForEach-Object { "- [ ] $_" }) -join "`n"
        $body = @"
**Plan step:** $($i.id) (docs/project_plan.md section $($i.sec))
**Owner:** $($i.owner) | **Reviewer:** $($i.reviewer)

### Acceptance criteria
$criteria

**Done when:** $($i.done)

Close via a PR with ``Closes #<this issue>`` and add a line to PROGRESS.md.
"@
        $file = Join-Path ([System.IO.Path]::GetTempPath()) "fraudlens_$($i.id).md"
        [System.IO.File]::WriteAllText($file, $body, $utf8)
        $ghArgs = @("issue", "create", "--repo", $Repo, "--title", "$($i.id) $($i.title)", "--body-file", $file,
            "--label", "area:$($i.area),priority:$($i.prio),type:$($i.type)", "--milestone", "v0.1")
        $login = Get-Login $i.owner
        if ($login) { $ghArgs += @("--assignee", $login) }
        Invoke-Gh $ghArgs
        if ($DryRun) { Write-Host "  body: $file" }
    }
}
