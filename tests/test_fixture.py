"""Tests for the synthetic PaySim fixture (CI uses only this, never real data)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest
from pandas.api import types as ptypes

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import make_fixture  # noqa: E402
from paysim_schema import COLUMNS, PANDAS_DTYPES, invalid_mask  # noqa: E402

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv"
needs_fixture = pytest.mark.skipif(not FIXTURE.exists(), reason="fixture not generated yet (P1.1: make fixture)")


@pytest.fixture(scope="module")
def fixture_df() -> pd.DataFrame:
    if not FIXTURE.exists():
        pytest.skip("fixture not generated yet (P1.1: make fixture)")
    return pd.read_csv(FIXTURE)


def test_columns_in_paysim_order(fixture_df):
    assert list(fixture_df.columns) == COLUMNS


def test_dtypes(fixture_df):
    for col, dtype in PANDAS_DTYPES.items():
        series = fixture_df[col]
        if dtype == "int64":
            assert ptypes.is_integer_dtype(series), col
        elif dtype == "float64":
            assert ptypes.is_float_dtype(series), col
        else:
            assert ptypes.is_string_dtype(series) or ptypes.is_object_dtype(series), col
    # Casting to the declared schema must not fail.
    fixture_df.astype(PANDAS_DTYPES)


def test_size_is_about_5000(fixture_df):
    assert len(fixture_df) == make_fixture.DEFAULT_ROWS


def test_has_fraud(fixture_df):
    assert fixture_df["isFraud"].sum() >= 1


def test_fraud_pattern_transfer_then_cash_out_drains(fixture_df):
    fraud = fixture_df[fixture_df["isFraud"] == 1].reset_index(drop=True)
    transfers = fraud[fraud["type"] == "TRANSFER"]
    assert len(transfers) >= 1
    for i, t in transfers.iterrows():
        assert t["newbalanceOrig"] == 0 and t["amount"] == t["oldbalanceOrg"]
        c = fraud.loc[i + 1]
        assert c["type"] == "CASH_OUT"
        assert c["nameOrig"] == t["nameDest"]
        assert c["step"] == t["step"]
        assert c["amount"] == t["amount"] and c["newbalanceOrig"] == 0


def test_has_invalid_rows(fixture_df):
    assert invalid_mask(fixture_df).sum() >= 1


def test_valid_rows_are_not_flagged_invalid():
    df = make_fixture.generate()
    assert invalid_mask(df).sum() == make_fixture.N_INVALID


def test_deterministic_for_seed():
    pd.testing.assert_frame_equal(make_fixture.generate(123), make_fixture.generate(123))


def test_different_seed_differs():
    assert not make_fixture.generate(1).equals(make_fixture.generate(2))


@needs_fixture
def test_committed_fixture_matches_generator(tmp_path):
    out = tmp_path / "fixture.csv"
    make_fixture.write_csv(make_fixture.generate(), out)
    assert out.read_bytes() == FIXTURE.read_bytes(), "run `make fixture` and commit the result"
