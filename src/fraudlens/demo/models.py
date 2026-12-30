"""Demo models, trained on the synthetic fixture in a second. They only make the app usable without PaySim.

Their scores say nothing about the real models. Every version starts with "demo-", they live in their own folder,
and the database marks them as demo models.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from fraudlens.data.split import LABEL, load_config
from fraudlens.features.builder import build_features, load_registry
from fraudlens.models.calibration import RiskCalibrator
from fraudlens.models.final import load_final
from fraudlens.models.gbm import GbmModel
from fraudlens.models.logistic import LogisticModel
from fraudlens.models.registry import DEFAULT_ROOT, ModelBundle, new_version, save_model
from fraudlens.models.rules import RuleBaseline
from fraudlens.scoring.models import DEMO_PREFIX

DEMO_ROOT = DEFAULT_ROOT.parent / "demo_registry"
SMALL = {"num_leaves": 7, "min_data_in_leaf": 20, "learning_rate": 0.1}  # the fixture has only 5,000 rows
ROUNDS = 40
RULE_COLUMNS = ("type", "amount", "oldbalanceOrg")
NOTE = {"note": "demo model trained on synthetic fixture data; not evaluated"}


def train_demo_models(df: pd.DataFrame, root: Path = DEMO_ROOT, now: datetime | None = None) -> str:
    """Train and register all six demo models on valid fixture rows. Returns their version."""
    split, final, version = load_config(), load_final(), DEMO_PREFIX + new_version(now)
    train, calibration = (next(p for p in split.periods if p.name == n) for n in ("train", "calibration"))
    steps = (train.start, train.end)

    def save(bundle: ModelBundle) -> None:
        save_model(bundle, version=version, split=split, training_steps=steps, metrics=NOTE, root=root)

    for name, use_balance in (("rule_baseline", True), ("rule_amount_only", False)):
        save(ModelBundle(name, RULE_COLUMNS, RuleBaseline(final[name]["amount_threshold"], use_balance)))
    y = df[LABEL].to_numpy()
    in_train = df["step"].between(*steps).to_numpy()
    in_calibration = df["step"].between(calibration.start, calibration.end).to_numpy()
    for feature_set, features in load_registry().feature_sets.items():
        X = build_features(df, feature_set).X
        logistic = LogisticModel(final["logistic"]["class_weight"])
        for kind, model in (("logistic", logistic), ("lightgbm", GbmModel(SMALL, ROUNDS, num_threads=1))):
            model.fit(X[in_train], y[in_train])
            raw = model.raw_score(X[in_calibration])
            calibrator = RiskCalibrator("platt").fit(raw, y[in_calibration], df["step"][in_calibration], split)
            save(ModelBundle(f"{kind}_{feature_set}", tuple(features), model, calibrator))
    return version
