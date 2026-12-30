"""Model selection on train and calibration only (P2.1-P2.5). Never reads a row after step 500.

    python scripts/select_models.py rules      # tune the rule threshold on train

Each stage writes artifacts/selection/<stage>.json. The final choices are copied by hand into
configs/final_models.yaml, which `make evaluate` uses. Results are explained in docs/model_selection.md.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd
from sklearn.metrics import average_precision_score

from fraudlens.data.load import load_until
from fraudlens.data.split import LABEL, load_config
from fraudlens.models.rules import reference_rule_score, tune_threshold

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "artifacts" / "selection"


def period_masks(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    split = load_config()
    periods = {p.name: p for p in split.periods}
    train = df["step"].between(periods["train"].start, periods["train"].end)
    calibration = df["step"].between(periods["calibration"].start, periods["calibration"].end)
    assert (train | calibration).all(), "model selection must not see rows after calibration"
    return train, calibration


def stage_rules(df: pd.DataFrame) -> dict:
    train, calibration = period_masks(df)
    rule, table = tune_threshold(df[train], load_config())
    cal = df[calibration]
    fired = rule.fired(cal)
    y = cal[LABEL].to_numpy()
    flagged = fired.any(axis=1).to_numpy()
    reference = reference_rule_score(cal)
    return {
        "threshold_search_train": table.to_dict("records"),
        "amount_threshold": rule.amount_threshold,
        "calibration": {
            "pr_auc": average_precision_score(y, rule.score(cal)),
            "flagged_rows": int(flagged.sum()),
            "flagged_frauds": int(y[flagged].sum()),
            "fires": {name: int(fired[name].sum()) for name in fired},
            "reference_rule_flagged": int(reference.sum()),
            "reference_rule_frauds": int(y[reference > 0].sum()),
            "frauds": int(y.sum()),
        },
    }


STAGES = {"rules": stage_rules}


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
