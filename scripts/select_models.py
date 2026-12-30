"""Model selection on train and calibration only (P2.1-P2.5). Never reads a row after step 500.

    python scripts/select_models.py rules      # tune the rule threshold on train
    python scripts/select_models.py logistic   # class weights or none, compared on calibration
    python scripts/select_models.py gbm        # LightGBM search, time-ordered folds inside train
    python scripts/select_models.py history    # which destination-history features to keep, on calibration
    python scripts/select_models.py calibration  # Platt or isotonic: fit on 401-450, compare on 451-500

Each stage writes artifacts/selection/<stage>.json. The final choices are copied by hand into
configs/final_models.yaml, which `make evaluate` uses. Results are explained in docs/model_selection.md.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from multiprocessing import get_context
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

from fraudlens.data.load import load_until
from fraudlens.data.split import LABEL, load_config
from fraudlens.features.builder import build_features, load_registry
from fraudlens.models.calibration import choose_method
from fraudlens.models.gbm import FIXED_PARAMS, GbmModel, categorical_positions, to_matrix
from fraudlens.models.logistic import LogisticModel
from fraudlens.models.rules import RISKY_TYPES, RuleBaseline, reference_rule_score, tune_threshold

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "artifacts" / "selection"


def period_masks(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    split = load_config()
    periods = {p.name: p for p in split.periods}
    train = df["step"].between(periods["train"].start, periods["train"].end)
    calibration = df["step"].between(periods["calibration"].start, periods["calibration"].end)
    assert (train | calibration).all(), "model selection must not see rows after calibration"
    return train, calibration


class OldRule(RuleBaseline):
    """The first version of the balance rule (amount >= 0.99 * balance), kept only to show why it was changed."""

    @staticmethod
    def _about_whole_balance(amount: np.ndarray, balance: np.ndarray) -> np.ndarray:
        return amount >= 0.99 * balance


def rule_numbers(rule: RuleBaseline, df: pd.DataFrame) -> dict:
    """Precision and recall of the flagged rows, PR-AUC of the ranking, and how often each rule fires."""
    y = df[LABEL].to_numpy() == 1
    scope = df["type"].isin(RISKY_TYPES).to_numpy()
    score, fired = rule.score(df), rule.fired(df)
    flagged = score > 0
    return {
        "flagged": int(flagged.sum()),
        "frauds_flagged": int((flagged & y).sum()),
        "precision": float(y[flagged].mean()),
        "recall": float(flagged[y].mean()),
        "pr_auc": average_precision_score(y, score),
        "fires_legit": {c: int((fired[c] & ~y).sum()) for c in fired},
        "fires_fraud": {c: int((fired[c] & y).sum()) for c in fired},
        "legit_transfer_cash_out": int((scope & ~y).sum()),
        "fraud_transfer_cash_out": int((scope & y).sum()),
    }


def stage_rules(df: pd.DataFrame) -> dict:
    train, calibration = period_masks(df)
    versions = {
        "old balance rule": (OldRule, True),
        "corrected rule": (RuleBaseline, True),
        "amount only": (RuleBaseline, False),
    }
    out: dict = {}
    for name, (rule_type, use_balance) in versions.items():
        rule, table = tune_threshold(df[train], load_config(), use_balance=use_balance, rule_type=rule_type)
        out[name] = {
            "amount_threshold": rule.amount_threshold,
            "threshold_search_train": {f"{t:.0f}": p for t, p in table.itertuples(index=False)},
            "train": rule_numbers(rule, df[train]),
            "calibration": rule_numbers(rule, df[calibration]),
        }
    y = df.loc[calibration, LABEL].to_numpy()
    reference = reference_rule_score(df[calibration]) > 0
    out["isFlaggedFraud on calibration"] = {"flagged": int(reference.sum()), "frauds": int(y[reference].sum())}
    return out


def feature_table(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """All model columns once, plus the column list of each feature set."""
    sets = {name: list(columns) for name, columns in load_registry().feature_sets.items()}
    return build_features(df, list(dict.fromkeys(c for columns in sets.values() for c in columns))).X, sets


def stage_logistic(df: pd.DataFrame) -> dict:
    train, calibration = period_masks(df)
    y_train, y_cal = df.loc[train, LABEL].to_numpy(), df.loc[calibration, LABEL].to_numpy()
    X, sets = feature_table(df)
    rows = []
    for name, columns in sets.items():
        X_train, X_cal = X.loc[train, columns], X.loc[calibration, columns]
        for weight in (None, "balanced"):
            start = time.perf_counter()
            model = LogisticModel(weight).fit(X_train, y_train)
            p = model.probability(X_cal)
            rows.append(
                {
                    "feature_set": name,
                    "class_weight": weight,
                    "pr_auc_calibration": average_precision_score(y_cal, p),
                    "brier_calibration": brier_score_loss(y_cal, p),
                    "fit_seconds": round(time.perf_counter() - start, 1),
                }
            )
            print(rows[-1], flush=True)
    return {"runs": rows}


# --- LightGBM search. Each fold trains on the past and validates on the 50 steps after it.
FOLDS = ((250, 300), (300, 350), (350, 400))  # (last train step, last validation step)
GRID = [
    {"num_leaves": leaves, "min_data_in_leaf": min_leaf, "lambda_l2": l2, "learning_rate": 0.05}
    for leaves, min_leaf, l2 in product((15, 63), (100, 1000), (0.0, 10.0))
]
ROUNDS = (100, 200, 300)
WORKERS, THREADS = 3, 4


def _search_fold(folder: str, columns: list[int], last_train: int, last_valid: int) -> list[dict]:
    """All grid points for one fold and one feature set. Reads shared arrays from disk (memory-mapped)."""
    X, y, step = (np.load(f"{folder}/{name}.npy", mmap_mode="r") for name in ("X", "y", "step"))
    fit, valid = step <= last_train, (step > last_train) & (step <= last_valid)
    base = {**FIXED_PARAMS, "num_threads": THREADS}
    data = lgb.Dataset(X[fit][:, columns], label=y[fit], categorical_feature=[0], params=base).construct()
    X_valid, y_valid = X[valid][:, columns], y[valid]
    rows = []
    for i, params in enumerate(GRID):
        booster = lgb.train({**base, **params}, data, num_boost_round=max(ROUNDS))
        for rounds in ROUNDS:
            score = booster.predict(X_valid, raw_score=True, num_iteration=rounds, num_threads=THREADS)
            pr_auc = average_precision_score(y_valid, score)
            rows.append({"grid": i, "rounds": rounds, "fold": last_valid, "pr_auc": pr_auc})
    return rows


def stage_gbm(df: pd.DataFrame) -> dict:
    train, _ = period_masks(df)
    df = df[train]
    X, sets = feature_table(df)
    assert categorical_positions(X) == [0]
    tasks = [(name, *fold) for name in ("without_drain", "with_drain") for fold in FOLDS]
    with tempfile.TemporaryDirectory() as folder:
        np.save(f"{folder}/X.npy", to_matrix(X).astype(np.float32))
        np.save(f"{folder}/y.npy", df[LABEL].to_numpy())
        np.save(f"{folder}/step.npy", df["step"].to_numpy())
        positions = {name: [X.columns.get_loc(c) for c in columns] for name, columns in sets.items()}
        del X, df
        with ProcessPoolExecutor(WORKERS, mp_context=get_context("spawn")) as pool:
            jobs = [pool.submit(_search_fold, folder, positions[name], a, b) for name, a, b in tasks]
            rows = [{"feature_set": t[0], **r} for t, job in zip(tasks, jobs, strict=True) for r in job.result()]
    table = pd.DataFrame(rows).pivot_table(index=["grid", "rounds"], columns=["feature_set", "fold"], values="pr_auc")
    mean = table.mean(axis=1)
    grid, rounds = mean.idxmax()
    print(table.round(4).to_string())
    print(mean.round(4).to_string())
    return {
        "grid": GRID,
        "runs": rows,
        "mean_pr_auc": [{"grid": int(g), "rounds": int(r), "mean": float(v)} for (g, r), v in mean.items()],
        "best": {"params": GRID[grid], "num_rounds": int(rounds), "mean_pr_auc": float(mean.max())},
    }


# --- Destination history: which features hold up when recent history becomes rare?
HISTORY_24 = ["dest_prior_txn_count_24h", "dest_prior_amount_24h"]
HISTORY_OPTIONS = {
    "24 steps": HISTORY_24,
    "seen before": ["dest_seen_before"],
    "both": [*HISTORY_24, "dest_seen_before"],
    "none": [],
}


def _history_run(folder: str, model_name: str, feature_set: str, columns: list[str], gbm: dict) -> dict:
    fit, cal = pd.read_pickle(f"{folder}/fit.pkl"), pd.read_pickle(f"{folder}/cal.pkl")
    y, y_cal, step = fit.pop(LABEL).to_numpy(), cal.pop(LABEL).to_numpy(), cal.pop("step").to_numpy()
    if model_name == "logistic":
        model = LogisticModel("balanced")
    else:
        model = GbmModel(gbm["params"], gbm["num_rounds"], num_threads=THREADS)
    model.fit(fit[columns], y)
    score = model.raw_score(cal[columns])
    # Stress test: what if no calibration row had any 24-step history, as is nearly the case after step 500?
    stressed = cal[columns].assign(**{c: np.zeros(len(cal), cal[c].dtype) for c in columns if c in HISTORY_24})
    early = step <= 450
    return {
        "model": model_name,
        "feature_set": feature_set,
        "pr_auc_401_500": average_precision_score(y_cal, score),
        "pr_auc_401_450": average_precision_score(y_cal[early], score[early]),
        "pr_auc_451_500": average_precision_score(y_cal[~early], score[~early]),
        "pr_auc_stress": average_precision_score(y_cal, model.raw_score(stressed)),
    }


def stage_history(df: pd.DataFrame) -> dict:
    gbm = json.loads((OUT_DIR / "gbm.json").read_text(encoding="utf-8"))["best"]
    train, calibration = period_masks(df)
    names = [f for s in load_registry().feature_sets.values() for f in s if f not in HISTORY_OPTIONS["both"]]
    names = list(dict.fromkeys(names))
    without = [f for f in names if not load_registry().fields[f].reveals_drain]
    table = build_features(df, [*names, *HISTORY_OPTIONS["both"]]).X.assign(**{LABEL: df[LABEL]})
    tasks = [
        (option, model, feature_set, [*base, *extra])
        for option, extra in HISTORY_OPTIONS.items()
        for feature_set, base in (("with_drain", names), ("without_drain", without))
        for model in ("lightgbm", "logistic")
    ]
    with tempfile.TemporaryDirectory() as folder:
        table[train].to_pickle(f"{folder}/fit.pkl")
        table[calibration].assign(step=df.loc[calibration, "step"]).to_pickle(f"{folder}/cal.pkl")
        del table, df
        with ProcessPoolExecutor(2, mp_context=get_context("spawn")) as pool:
            jobs = [pool.submit(_history_run, folder, m, s, columns, gbm) for _, m, s, columns in tasks]
            rows = [{"history": t[0], **job.result()} for t, job in zip(tasks, jobs, strict=True)]
    print(pd.DataFrame(rows).round(4).to_string())
    return {"runs": rows}


# --- Calibration method per model and feature set.
FIT_UNTIL = 450


def stage_calibration(df: pd.DataFrame) -> dict:
    gbm = json.loads((OUT_DIR / "gbm.json").read_text(encoding="utf-8"))["best"]
    train, calibration = period_masks(df)
    y_train, y_cal = df.loc[train, LABEL].to_numpy(), df.loc[calibration, LABEL].to_numpy()
    steps, second = df.loc[calibration, "step"], (df.loc[calibration, "step"] > FIT_UNTIL).to_numpy()
    X, sets = feature_table(df)
    rows = []
    for name, columns in sets.items():
        for kind in ("logistic", "lightgbm"):
            model = LogisticModel("balanced") if kind == "logistic" else GbmModel(gbm["params"], gbm["num_rounds"])
            model.fit(X.loc[train, columns], y_train)
            X_cal = X.loc[calibration, columns]
            method, brier = choose_method(model.raw_score(X_cal), y_cal, steps, load_config(), FIT_UNTIL)
            before = brier_score_loss(y_cal[second], model.probability(X_cal)[second])
            rows.append({"model": kind, "feature_set": name, "uncalibrated": before, **brier, "chosen": method})
            print(rows[-1], flush=True)
    return {"fit_until": FIT_UNTIL, "runs": rows}


STAGES = {
    "rules": stage_rules,
    "logistic": stage_logistic,
    "gbm": stage_gbm,
    "history": stage_history,
    "calibration": stage_calibration,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stage", choices=list(STAGES))
    args = parser.parse_args(argv)
    start = time.perf_counter()
    result = STAGES[args.stage](load_until("calibration", load_config()))
    result["seconds"] = round(time.perf_counter() - start, 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{args.stage}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
