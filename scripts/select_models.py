"""Model selection on train and calibration only (P2.1-P2.5). Never reads a row after step 500.

    python scripts/select_models.py rules      # tune the rule threshold on train
    python scripts/select_models.py logistic   # class weights or none, compared on calibration

Each stage writes artifacts/selection/<stage>.json. The final choices are copied by hand into
configs/final_models.yaml, which `make evaluate` uses. Results are explained in docs/model_selection.md.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

from fraudlens.data.load import load_until
from fraudlens.data.split import LABEL, load_config
from fraudlens.features.builder import build_features, load_registry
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


STAGES = {"rules": stage_rules, "logistic": stage_logistic}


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
