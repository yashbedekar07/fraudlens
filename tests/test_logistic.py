"""Logistic regression (P2.2): pipeline, explanations, determinism. Synthetic data only."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fraudlens.features import builder
from fraudlens.models.logistic import LogisticModel

FIXTURE = Path(__file__).parent / "fixtures" / "paysim_fixture.csv"


@pytest.fixture(scope="module")
def data() -> pd.DataFrame:
    df = pd.read_csv(FIXTURE)
    df = df[(df["step"] >= 1) & (df["amount"] > 0) & (df["oldbalanceOrg"] >= 0) & (df["oldbalanceDest"] >= 0)]
    df = df[df["type"].isin(["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]) & df["isFraud"].isin([0, 1])]
    return df.reset_index(drop=True)


@pytest.fixture(scope="module", params=["with_drain", "without_drain"])
def fitted(request, data):
    X = builder.build_features(data, request.param).X
    y = data["isFraud"].to_numpy()
    return LogisticModel().fit(X, y), X, y


def test_explanation_adds_up_to_the_raw_score(fitted):
    model, X, _ = fitted
    e = model.explain(X)
    assert tuple(e.contributions.columns) == model.features
    np.testing.assert_allclose(e.total(), model.raw_score(X), atol=1e-8)


def test_contribution_is_coefficient_times_standardised_value(fitted):
    model, X, _ = fitted
    mean, std = X["log_amount"].mean(), X["log_amount"].std(ddof=0)
    names = list(model.pipeline.named_steps["prepare"].get_feature_names_out())
    coefficient = model.pipeline.named_steps["model"].coef_[0][names.index("log_amount")]
    expected = coefficient * (X["log_amount"] - mean) / std
    np.testing.assert_allclose(model.explain(X).contributions["log_amount"], expected, atol=1e-8)


def test_type_is_one_hot_and_reported_as_one_feature(fitted):
    model, X, _ = fitted
    per_type = model.explain(X).contributions["type"].groupby(X["type"].astype(str)).nunique()
    assert (per_type == 1).all()
    assert sum(n.startswith("type_") for n in model.pipeline.named_steps["prepare"].get_feature_names_out()) == 5


def test_probability_is_the_sigmoid_of_the_raw_score_and_learns(fitted):
    model, X, y = fitted
    p = model.probability(X)
    assert ((p > 0) & (p < 1)).all()
    np.testing.assert_allclose(np.log(p / (1 - p)), model.raw_score(X), atol=1e-6)
    assert p[y == 1].mean() > 2 * p[y == 0].mean()


def test_same_data_gives_the_same_model(fitted):
    model, X, y = fitted
    np.testing.assert_array_equal(LogisticModel().fit(X, y).raw_score(X), model.raw_score(X))


def test_balanced_weights_raise_the_scores(fitted):
    model, X, y = fitted
    assert LogisticModel("balanced").fit(X, y).probability(X).mean() > model.probability(X).mean()
    with pytest.raises(ValueError, match="class_weight"):
        LogisticModel("heavy")


def test_wrong_columns_are_refused(fitted):
    model, X, _ = fitted
    with pytest.raises(ValueError, match="expects columns"):
        model.raw_score(X[list(X.columns)[::-1]])


def test_top_contributions_are_sorted_by_size(fitted):
    model, X, _ = fitted
    top = model.explain(X).top(X.index[0], 3)
    assert len(top) == 3 and top.abs().is_monotonic_decreasing
