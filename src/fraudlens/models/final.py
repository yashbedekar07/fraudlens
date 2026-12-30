"""The frozen Phase 2 choices (configs/final_models.yaml) and how a model is built from them."""

from __future__ import annotations

from pathlib import Path

import yaml

from fraudlens.models.calibration import METHODS
from fraudlens.models.gbm import GbmModel
from fraudlens.models.logistic import LogisticModel

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FINAL = REPO_ROOT / "configs" / "final_models.yaml"
KINDS = ("logistic", "lightgbm")


def load_final(path: Path = DEFAULT_FINAL) -> dict:
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    required = {"seed", "rule_baseline", "rule_amount_only", "feature_sets"}
    required |= {"logistic", "lightgbm", "calibration", "evaluation"}
    missing = required - set(config)
    if missing:
        raise ValueError(f"{path} is missing {sorted(missing)}")
    for kind in KINDS:
        for feature_set in config["feature_sets"]:
            method = config["calibration"][kind][feature_set]
            if method not in METHODS:
                raise ValueError(f"unknown calibration method {method!r} for {kind} {feature_set}")
    return config


def new_model(kind: str, config: dict) -> LogisticModel | GbmModel:
    """An unfitted model with the frozen settings."""
    if kind == "logistic":
        return LogisticModel(config["logistic"]["class_weight"])
    if kind == "lightgbm":
        return GbmModel(config["lightgbm"]["params"], config["lightgbm"]["num_rounds"])
    raise ValueError(f"unknown model {kind!r}; use one of {KINDS}")
