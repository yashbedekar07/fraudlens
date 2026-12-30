"""Model registry (P2.8): metadata, hash check, leaky models refused. Synthetic data only."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fraudlens.data.split import load_config
from fraudlens.features.builder import FeatureAvailabilityError, build_features
from fraudlens.models import registry
from fraudlens.models.calibration import RiskCalibrator
from fraudlens.models.gbm import GbmModel
from fraudlens.models.logistic import LogisticModel
from fraudlens.models.registry import ModelBundle, ModelRegistryError, load_model, save_model
from fraudlens.models.rules import RuleBaseline

FIXTURE = Path(__file__).parent / "fixtures" / "paysim_fixture.csv"
SPLIT = load_config()


@pytest.fixture(scope="module")
def data() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(FIXTURE)
    df = df[(df["step"] >= 1) & (df["amount"] > 0) & (df["oldbalanceOrg"] >= 0) & (df["oldbalanceDest"] >= 0)]
    df = df[df["type"].isin(["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]) & df["isFraud"].isin([0, 1])]
    df = df.reset_index(drop=True)
    return df, build_features(df).X


@pytest.fixture(scope="module", params=["logistic", "lightgbm"])
def bundle(request, data) -> ModelBundle:
    df, X = data
    model = LogisticModel("balanced") if request.param == "logistic" else GbmModel({"num_leaves": 7}, 20, 2)
    model.fit(X, df["isFraud"])
    cal = df["step"].between(401, 500).to_numpy()
    calibrator = RiskCalibrator("isotonic")
    calibrator.fit(model.raw_score(X[cal]), df["isFraud"][cal], df["step"][cal], SPLIT)
    return ModelBundle(request.param, tuple(X.columns), model, calibrator)


def _save(bundle, root, version="v1", metrics=None):
    metrics = metrics or {"pr_auc": 0.5}
    return save_model(bundle, version=version, split=SPLIT, training_steps=(1, 400), metrics=metrics, root=root)


def test_round_trip_and_metadata(bundle, data, tmp_path):
    _, X = data
    _save(bundle, tmp_path)
    loaded, meta = load_model(bundle.name, root=tmp_path)
    np.testing.assert_array_equal(loaded.raw_score(X), bundle.raw_score(X))
    np.testing.assert_array_equal(loaded.simulated_risk_estimate(X), bundle.simulated_risk_estimate(X))
    assert len(meta["sha256"]) == 64 and meta["training_steps"] == [1, 400]
    assert meta["metrics"] == {"pr_auc": 0.5} and meta["output_name"] == "simulated risk estimate"
    assert meta["feature_registry"] == registry.feature_registry_info()
    assert [p["name"] for p in meta["split"]["periods"]] == ["train", "calibration", "test", "later"]
    assert meta["calibration"]["method"] == "isotonic" and meta["created_at"] and meta["git_commit"]


def test_changed_model_file_does_not_load(bundle, tmp_path):
    folder = _save(bundle, tmp_path)
    content = bytearray((folder / "model.joblib").read_bytes())
    content[len(content) // 2] ^= 1  # one flipped bit
    (folder / "model.joblib").write_bytes(content)
    with pytest.raises(ModelRegistryError, match="SHA-256"):
        load_model(bundle.name, root=tmp_path)


def test_changed_hash_or_missing_parts_do_not_load(bundle, tmp_path):
    folder = _save(bundle, tmp_path)
    meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    (folder / "metadata.json").write_text(json.dumps({**meta, "sha256": "0" * 64}), encoding="utf-8")
    with pytest.raises(ModelRegistryError, match="SHA-256"):
        load_model(bundle.name, root=tmp_path)
    (folder / "metadata.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ModelRegistryError, match="incomplete"):
        load_model(bundle.name, root=tmp_path)
    with pytest.raises(ModelRegistryError, match="no version"):
        load_model("unknown", root=tmp_path)


def test_other_feature_registry_does_not_load(bundle, tmp_path, monkeypatch):
    _save(bundle, tmp_path)
    monkeypatch.setattr(registry, "feature_registry_info", lambda: {"version": 0, "sha256": "other"})
    with pytest.raises(ModelRegistryError, match="different feature registry"):
        load_model(bundle.name, root=tmp_path)


def test_versions_are_never_overwritten_and_latest_is_the_newest(bundle, tmp_path):
    _save(bundle, tmp_path, "20270101T000000Z")
    _save(bundle, tmp_path, "20270102T000000Z", {"pr_auc": 0.6})
    assert load_model(bundle.name, root=tmp_path)[1]["version"] == "20270102T000000Z"
    assert load_model(bundle.name, "20270101T000000Z", root=tmp_path)[1]["metrics"] == {"pr_auc": 0.5}
    with pytest.raises(ModelRegistryError, match="never overwritten"):
        _save(bundle, tmp_path, "20270101T000000Z")


@pytest.mark.parametrize("bad", ["../x", "a/b", "", ".hidden", "a..b"])
def test_paths_cannot_escape_the_registry(bundle, tmp_path, bad):
    with pytest.raises(ModelRegistryError, match="invalid"):
        _save(bundle, tmp_path, bad)


@pytest.mark.parametrize("leaky", ["newbalanceOrig", "newbalanceDest", "isFlaggedFraud", "isFraud"])
def test_a_model_with_a_masked_feature_cannot_be_registered(bundle, tmp_path, leaky):
    with pytest.raises(FeatureAvailabilityError, match="masked"):
        _save(ModelBundle("leaky", (*bundle.features, leaky), bundle.model), tmp_path)
    assert not (tmp_path / "leaky").exists()


def test_rule_baseline_has_a_rank_but_no_risk_estimate(data, tmp_path):
    df, _ = data
    rule = ModelBundle("rule_baseline", ("type", "amount", "oldbalanceOrg"), RuleBaseline(1000.0))
    _save(rule, tmp_path)
    loaded, meta = load_model("rule_baseline", root=tmp_path)
    np.testing.assert_array_equal(loaded.raw_score(df), RuleBaseline(1000.0).score(df))
    assert meta["calibration"] is None
    with pytest.raises(ModelRegistryError, match="no calibrator"):
        loaded.simulated_risk_estimate(df)


def test_commit_is_read_from_the_git_folder(tmp_path):
    assert registry.current_commit(tmp_path) == "unknown"
    (tmp_path / ".git" / "refs" / "heads").mkdir(parents=True)
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/x\n")
    (tmp_path / ".git" / "packed-refs").write_text("# pack\nabc123 refs/heads/x\n")
    assert registry.current_commit(tmp_path) == "abc123"
    (tmp_path / ".git" / "refs" / "heads" / "x").write_text("def456\n")
    assert registry.current_commit(tmp_path) == "def456"
