"""The whole evaluation on the synthetic fixture: same numbers twice, leaky config refused. No PaySim data."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from fraudlens.data.split import load_config
from fraudlens.eval.cost import load_costs
from fraudlens.features import builder
from fraudlens.models.final import load_final

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import evaluate  # noqa: E402
import evaluation_report  # noqa: E402
import select_models  # noqa: E402
from paysim_schema import invalid_mask  # noqa: E402


@pytest.fixture(scope="module")
def config() -> dict:
    """The real frozen config, only made smaller so the test is quick."""
    config = copy.deepcopy(load_final())
    config["lightgbm"]["num_rounds"] = 20
    config["lightgbm"]["params"]["min_data_in_leaf"] = 5
    config["evaluation"]["bootstrap"]["draws"] = 20
    return config


@pytest.fixture(scope="module")
def data() -> pd.DataFrame:
    df = pd.read_csv(REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv")
    df = df[~invalid_mask(df)].sort_values("step", kind="stable").reset_index(drop=True)
    # Squeeze the timeline into steps 301-743, so every period has enough of the 80 frauds to resample.
    return df.assign(step=301 + (df["step"] - 1) * 443 // 744)


@pytest.fixture(scope="module")
def results(config, data, tmp_path_factory) -> tuple[dict, dict]:
    runs = []
    for name in ("a", "b"):
        root = tmp_path_factory.mktemp(name)
        out = evaluate.run(data[evaluate.COLUMNS], config, load_config(), load_costs(), root, evaluate.Clock())
        out.pop("registry_version")
        runs.append(out)
    return runs[0], runs[1]


def test_two_runs_give_identical_metrics(results):
    a, b = (json.dumps(r, sort_keys=True, allow_nan=False) for r in results)
    assert a == b


def test_every_method_is_evaluated_at_every_capacity_and_cost(results, config):
    for period in ("calibration", "test", "later"):
        methods = results[0]["periods"][period]["methods"]
        assert set(methods) == set(evaluation_report.LABELS)
        for m in methods.values():
            assert [int(c) for c in m["capacity"]] == config["evaluation"]["capacities_per_day"]
            for row in m["capacity"].values():
                assert set(row["cost"]) == {"low", "high"}
                assert row["recall"] <= row["best_recall"] <= 1
                assert row["alerts"] <= row["capacity"]


def test_queue_is_ordered_by_the_raw_score_not_the_calibrated_one(config, monkeypatch):
    """Calibration that gives every row the same value must not change any alert, metric or cost."""
    period = next(p for p in load_config().periods if p.name == "test")
    rng = np.random.default_rng(42)
    n = 400
    y = (rng.random(n) < 0.1).astype("int8")
    raw = y + rng.normal(size=n)
    step = rng.integers(period.start, period.end + 1, n)
    seen = []
    original = evaluate.capacity.select_alerts
    monkeypatch.setattr(
        evaluate.capacity, "select_alerts", lambda score, *rest: seen.append(score) or original(score, *rest)
    )
    boot = config["evaluation"]["bootstrap"]
    draws = evaluate.bootstrap.draw_blocks(period, boot["block_steps"], 10, 42)
    outputs = []
    for estimate in (np.full(n, 0.01), rng.random(n)):
        s = evaluate.Scored(period, y, np.full(n, 5.0), step, {"m": raw}, {"m": estimate}, {"m": estimate}, {})
        out, _ = evaluate.evaluate_method(s, "m", config, load_costs(), 0.1, draws)
        outputs.append({k: out[k] for k in ("pr_auc", "capacity", "cost_curve")})
    assert outputs[0] == outputs[1]
    assert seen and all(score is raw for score in seen)


def test_report_shows_both_feature_sets_next_to_their_own_rule(results, config):
    text = evaluation_report.side_by_side(results[0]["periods"]["test"]["methods"], ["100", "500", "2000"], ["low"])
    header = text.splitlines()[0]
    assert header.index("with_drain") < header.index("whole balance") < header.index("without_drain")
    assert header.index("without_drain") < header.index("amount only")


def test_report_names_the_output_and_contains_every_section(results, config, tmp_path):
    path = tmp_path / "docs" / "report.md"
    evaluation_report.write_report(results[0], config, load_costs(), path, path.parent / "figures")
    text = path.read_text(encoding="utf-8")
    for heading in (
        "Summary",
        "Class balance",
        "Expected cost",
        "Target",
        "Calibration",
        "Leakage",
        "Limitations",
        "How the review",
    ):
        assert f"## {heading}" in text
    assert "simulated risk estimate" in text and "our own assumption" in text
    assert {p.name for p in (path.parent / "figures").iterdir()} == {
        "pr_curves_test.png",
        "reliability_test.png",
        "cost_curves_test.png",
    }


def test_leaky_config_is_refused_by_the_normal_registry_and_builder(data):
    raw = yaml.safe_load(evaluate.LEAKY_CONFIG.read_text(encoding="utf-8"))
    assert raw["never_deploy"] is True
    with pytest.raises(builder.RegistryError, match="post_event field cannot be a model feature"):
        builder.parse_registry(raw)
    with pytest.raises(builder.FeatureAvailabilityError, match="masked"):
        builder.build_features(data, raw["extra_features"])


def test_model_selection_refuses_rows_after_calibration(data):
    with pytest.raises(AssertionError, match="after calibration"):
        select_models.period_masks(data)
    train, calibration = select_models.period_masks(data[data["step"] <= 500])
    assert train.sum() and calibration.sum()
