"""convert_parquet.py on the synthetic fixture (never on real PaySim data)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import convert_parquet  # noqa: E402
from conftest import requires_parquet  # noqa: E402
from paysim_schema import COLUMNS  # noqa: E402

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv"


@requires_parquet
@pytest.mark.skipif(not FIXTURE.exists(), reason="fixture not generated (make fixture)")
def test_pyarrow_engine_writes_typed_parquet(tmp_path):
    out = tmp_path / "fixture.parquet"
    rows, fraud = convert_parquet.convert(FIXTURE, out, engine="pyarrow")

    csv = pd.read_csv(FIXTURE)
    assert rows == len(csv)
    assert fraud == int(csv["isFraud"].sum()) > 0

    df = pd.read_parquet(out)
    assert list(df.columns) == COLUMNS
    assert str(df["step"].dtype) == "int32"
    assert str(df["amount"].dtype) == "float64"
    assert str(df["isFraud"].dtype) == "int8"
    pd.testing.assert_series_equal(df["amount"], csv["amount"], check_names=False)
