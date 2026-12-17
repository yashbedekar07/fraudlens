"""Shared PaySim schema: column order, dtypes and row-validity rules.

Used by convert_parquet.py, make_fixture.py and the tests so that all of them
agree on what a PaySim row looks like.
"""

from __future__ import annotations

import pandas as pd

COLUMNS: list[str] = [
    "step",
    "type",
    "amount",
    "nameOrig",
    "oldbalanceOrg",
    "newbalanceOrig",
    "nameDest",
    "oldbalanceDest",
    "newbalanceDest",
    "isFraud",
    "isFlaggedFraud",
]

# pandas dtypes
PANDAS_DTYPES: dict[str, str] = {
    "step": "int64",
    "type": "string",
    "amount": "float64",
    "nameOrig": "string",
    "oldbalanceOrg": "float64",
    "newbalanceOrig": "float64",
    "nameDest": "string",
    "oldbalanceDest": "float64",
    "newbalanceDest": "float64",
    "isFraud": "int64",
    "isFlaggedFraud": "int64",
}

# DuckDB column types for read_csv(columns=...)
DUCKDB_TYPES: dict[str, str] = {
    "step": "INTEGER",
    "type": "VARCHAR",
    "amount": "DOUBLE",
    "nameOrig": "VARCHAR",
    "oldbalanceOrg": "DOUBLE",
    "newbalanceOrig": "DOUBLE",
    "nameDest": "VARCHAR",
    "oldbalanceDest": "DOUBLE",
    "newbalanceDest": "DOUBLE",
    "isFraud": "TINYINT",
    "isFlaggedFraud": "TINYINT",
}

VALID_TYPES: frozenset[str] = frozenset(
    {"CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"}
)

BALANCE_COLUMNS = ["oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"]


def invalid_mask(df: pd.DataFrame) -> pd.Series:
    """True for rows that break basic PaySim invariants."""
    bad = (
        (df["step"] < 1)
        | (~df["type"].isin(VALID_TYPES))
        | (df["amount"] <= 0)
        | (~df["isFraud"].isin([0, 1]))
        | (~df["isFlaggedFraud"].isin([0, 1]))
    )
    for col in BALANCE_COLUMNS:
        bad |= df[col] < 0
    return bad
