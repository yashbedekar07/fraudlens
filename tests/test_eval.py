"""Evaluation library (P2.6): checked by hand and against scikit-learn. Made-up numbers only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import yaml
from sklearn.metrics import average_precision_score

from fraudlens.data.split import Period, load_config
from fraudlens.eval import bootstrap, capacity, cost, metrics

TEST = Period("test", 501, 600)


@pytest.fixture(scope="module")
def ranked() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(0)
    y = (rng.random(3000) < 0.05).astype(int)
    return y, np.round(y + rng.normal(0, 1, 3000), 1)  # rounding creates many ties


# ----------------------------------------------------------------------------- metrics
def test_pr_auc_matches_scikit_learn_with_ties_and_weights(ranked):
    y, score = ranked
    weight = np.random.default_rng(1).integers(0, 4, len(y))
    r = metrics.RankedLabels(y, score)
    assert r.pr_auc() == pytest.approx(average_precision_score(y, score), abs=1e-12)
    assert r.pr_auc(weight) == pytest.approx(average_precision_score(y, score, sample_weight=weight), abs=1e-12)


def test_recall_at_precision_by_hand():
    r = metrics.RankedLabels([1, 0, 1, 0, 0, 1], [6, 5, 4, 3, 2, 1])
    # precision after each row: 1, 1/2, 2/3, 1/2, 2/5, 1/2
    assert r.recall_at_precision(0.8) == pytest.approx(1 / 3)
    assert r.recall_at_precision(0.6) == pytest.approx(2 / 3)
    assert r.recall_at_precision(0.5) == 1.0
    assert metrics.RankedLabels([0, 1], [2, 1]).recall_at_precision(0.8) == 0.0
    with pytest.raises(ValueError, match="no fraud"):
        metrics.RankedLabels([0, 0], [1, 2]).pr_auc()


def test_prevalence_weights_and_brier(ranked):
    y, _ = ranked
    w = metrics.weights_for_prevalence(y, 0.01)
    assert (w * y).sum() / w.sum() == pytest.approx(0.01)
    assert metrics.brier([1, 0], [0.5, 0.0]) == pytest.approx(0.125)


def test_reliability_table_counts_every_row():
    table = metrics.reliability_table([0, 0, 1, 1], [0.0, 0.0002, 1.0, 0.99])
    assert table["rows"].sum() == 4
    assert table["fraud_share"].tolist()[0] == 0 and table["fraud_share"].tolist()[-1] == 1


def test_class_balance_per_period():
    df = pd.DataFrame({"step": [1, 400, 401, 501, 502], "isFraud": [0, 1, 0, 1, 1]})
    table = metrics.class_balance(df, load_config())
    assert table["rows"].to_dict() == {"train": 2, "calibration": 1, "test": 2}
    assert table["fraud_rate"].tolist() == [0.5, 0.0, 1.0]


# ----------------------------------------------------------------------------- capacity
def test_capacity_is_scaled_for_incomplete_days():
    # Steps 501-504 are the last 4 hours of day 20; 505-600 are four whole days.
    assert capacity.capacity_per_day(TEST, 100) == {20: 17, 21: 100, 22: 100, 23: 100, 24: 100}
    assert capacity.day_of([1, 24, 25]).tolist() == [0, 0, 1]
    with pytest.raises(ValueError, match="positive"):
        capacity.capacity_per_day(TEST, 0)


def test_alerts_per_day_by_hand():
    period = Period("two days", 1, 48)
    steps = np.array([1, 2, 3, 25, 26, 27])
    score = np.array([1.0, 3, 2, 9, 9, 9])
    amount = np.array([1.0, 1, 1, 5, 7, 7])
    y = np.array([1, 1, 0, 0, 1, 1])
    alerts = capacity.select_alerts(score, amount, steps, period, 1)
    assert alerts.tolist() == [False, True, False, False, True, False]  # tie: larger amount, then earlier row
    r = capacity.capacity_result(y, amount, steps, alerts, period, 1)
    assert (r.capacity, r.alerts, r.caught, r.precision, r.recall, r.best_recall) == (2, 2, 2, 1.0, 0.5, 0.5)
    assert (r.caught_amount, r.missed_amount, r.false_alerts) == (8.0, 8.0, 0)


def test_rows_a_rule_does_not_flag_are_never_alerts():
    steps = np.array([1, 2, 3])
    alerts = capacity.select_alerts([2, 0, 0], [1, 1, 1], steps, Period("p", 1, 24), 3, alertable=[True, False, False])
    assert alerts.tolist() == [True, False, False]
    with pytest.raises(ValueError, match="outside"):
        capacity.select_alerts([1], [1], np.array([601]), TEST, 5)


# ----------------------------------------------------------------------------- cost
def test_expected_cost_by_hand():
    s = cost.CostScenario("x", missed_fraud_share=0.5, false_alert=10, review=2)
    assert s.cost(missed_amount=1000, false_alerts=3, alerts=5) == 540
    assert s.cost(np.array([0, 1000]), np.array([0, 3]), np.array([5, 5])).tolist() == [10, 540]


def test_cost_file_has_two_review_cases_and_only_assumptions(tmp_path):
    scenarios = cost.load_costs()
    assert set(scenarios) == {"low", "high"}
    assert scenarios["low"].review < scenarios["high"].review
    raw = yaml.safe_load(cost.DEFAULT_COSTS.read_text(encoding="utf-8"))
    raw["false_alert"]["assumption"] = False
    (tmp_path / "c.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(cost.CostConfigError, match="assumption"):
        cost.load_costs(tmp_path / "c.yaml")
    (tmp_path / "c.yaml").write_text("version: 1\n", encoding="utf-8")
    with pytest.raises(cost.CostConfigError, match="incomplete"):
        cost.load_costs(tmp_path / "c.yaml")
    with pytest.raises(cost.CostConfigError, match="at least 0"):
        cost.CostScenario("x", 1.0, -1, 1)


# ----------------------------------------------------------------------------- bootstrap
def test_blocks_cover_the_period_and_draws_are_repeatable():
    ids = bootstrap.block_ids(np.arange(501, 601), TEST, 4)
    assert ids.min() == 0 and ids.max() == 24 and (np.bincount(ids) == 4).all()
    a = bootstrap.draw_blocks(TEST, 4, 50, seed=42)
    assert a.shape == (50, 25) and (a.sum(axis=1) == 25).all()
    np.testing.assert_array_equal(a, bootstrap.draw_blocks(TEST, 4, 50, seed=42))
    assert (a != bootstrap.draw_blocks(TEST, 4, 50, seed=43)).any()


def test_block_sums_give_the_same_totals_as_row_weights():
    ids = np.array([0, 0, 1, 2])
    values = np.array([1.0, 2.0, 4.0, 8.0])
    counts = np.array([2, 0, 1])
    assert counts @ bootstrap.block_sums(values, ids, 3) == (values * counts[ids]).sum() == 14


def test_interval_covers_the_middle_95_percent():
    assert bootstrap.interval(np.arange(1001)) == pytest.approx((25.0, 975.0))
