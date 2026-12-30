"""LightGBM (P2.3): TreeSHAP adds up to the raw score, determinism. Synthetic data only."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fraudlens.features import builder
from fraudlens.models.gbm import GbmModel, categorical_positions, to_matrix

FIXTURE = Path(__file__).parent / "fixtures" / "paysim_fixture.csv"
PARAMS = {"num_leaves": 15, "learning_rate": 0.1, "min_data_in_leaf": 20}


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
    return GbmModel(PARAMS, 40, num_threads=2).fit(X, y), X, y


def test_treeshap_plus_base_equals_the_raw_score(fitted):
    model, X, _ = fitted
    e = model.explain(X)
    assert tuple(e.contributions.columns) == model.features
    np.testing.assert_allclose(e.total(), model.raw_score(X), rtol=0, atol=1e-6)
    assert np.ptp(e.base) == 0  # one base value for the whole model
    assert e.contributions.abs().to_numpy().sum() > 0


def test_probability_matches_lightgbm(fitted):
    model, X, y = fitted
    p = model.probability(X)
    np.testing.assert_allclose(p, model.booster.predict(to_matrix(X)), atol=1e-12)
    assert p[y == 1].mean() > 2 * p[y == 0].mean()


@pytest.mark.parametrize("threads", [1, 2])
def test_same_seed_gives_the_same_model(fitted, threads):
    model, X, y = fitted
    again = GbmModel(PARAMS, 40, num_threads=threads).fit(X, y)
    np.testing.assert_allclose(again.raw_score(X), model.raw_score(X), rtol=0, atol=1e-9)


def test_type_is_a_category_and_cpu_and_seed_are_fixed(fitted):
    model, X, _ = fitted
    assert categorical_positions(X) == [0]
    assert model.booster.params["device_type"] == "cpu"
    assert model.booster.params["deterministic"] is True
    with pytest.raises(ValueError, match="fixed"):
        GbmModel({"seed": 1}, 10)


def test_wrong_columns_are_refused(fitted):
    model, X, _ = fitted
    with pytest.raises(ValueError, match="expects columns"):
        model.explain(X.iloc[:, 1:])
