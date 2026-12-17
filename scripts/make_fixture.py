"""Generate a seeded, synthetic PaySim-shaped CSV for tests and CI.

No real PaySim data is used. The output has the PaySim columns, ordinary
transactions, injected fraud (a TRANSFER that empties the victim's account into
a mule, followed by a CASH_OUT that drains the mule) and a few deliberately
invalid rows.

    python scripts/make_fixture.py                # default seed and path
    python scripts/make_fixture.py --seed 7 --out /tmp/x.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from paysim_schema import COLUMNS

DEFAULT_SEED = 42
DEFAULT_ROWS = 5_000
N_FRAUD_PAIRS = 40
N_INVALID = 10
MAX_STEP = 743  # PaySim covers 744 hourly steps
FLAG_THRESHOLD = 200_000.0  # PaySim flags TRANSFERs above this amount

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv"

_TYPES = ["CASH_OUT", "PAYMENT", "CASH_IN", "TRANSFER", "DEBIT"]
_TYPE_P = [0.35, 0.34, 0.22, 0.08, 0.01]


def _customer(rng: np.random.Generator, n: int) -> list[str]:
    return [f"C{x}" for x in rng.integers(100_000_000, 2_000_000_000, size=n)]


def _merchant(rng: np.random.Generator, n: int) -> list[str]:
    return [f"M{x}" for x in rng.integers(100_000_000, 2_000_000_000, size=n)]


def _normal_rows(rng: np.random.Generator, n: int) -> pd.DataFrame:
    types = rng.choice(_TYPES, size=n, p=_TYPE_P)
    amount = np.clip(rng.lognormal(mean=10.5, sigma=1.3, size=n), 1.0, 5_000_000.0)
    old_org = np.round(rng.lognormal(mean=10.0, sigma=1.8, size=n), 2)
    is_cash_in = types == "CASH_IN"
    new_org = np.where(is_cash_in, old_org + amount, np.maximum(old_org - amount, 0.0))

    is_payment = types == "PAYMENT"
    dest = np.where(is_payment, _merchant(rng, n), _customer(rng, n))
    old_dest = np.where(is_payment, 0.0, np.round(rng.lognormal(11.0, 1.5, size=n), 2))
    new_dest = np.where(
        is_payment,
        0.0,
        np.where(is_cash_in, np.maximum(old_dest - amount, 0.0), old_dest + amount),
    )
    return pd.DataFrame(
        {
            "step": rng.integers(1, MAX_STEP + 1, size=n),
            "type": types,
            "amount": amount,
            "nameOrig": _customer(rng, n),
            "oldbalanceOrg": old_org,
            "newbalanceOrig": new_org,
            "nameDest": dest,
            "oldbalanceDest": old_dest,
            "newbalanceDest": new_dest,
            "isFraud": 0,
            "isFlaggedFraud": 0,
        }
    )


def _fraud_rows(rng: np.random.Generator, n_pairs: int) -> pd.DataFrame:
    """TRANSFER victim -> mule (balance emptied), then CASH_OUT mule -> agent."""
    victims = _customer(rng, n_pairs)
    mules = _customer(rng, n_pairs)
    agents = _customer(rng, n_pairs)
    steps = rng.integers(1, MAX_STEP + 1, size=n_pairs)
    balances = np.round(rng.lognormal(mean=11.5, sigma=1.2, size=n_pairs), 2)
    rows = []
    for victim, mule, agent, step, bal in zip(victims, mules, agents, steps, balances, strict=True):
        rows.append(
            {
                "step": step,
                "type": "TRANSFER",
                "amount": bal,
                "nameOrig": victim,
                "oldbalanceOrg": bal,
                "newbalanceOrig": 0.0,
                "nameDest": mule,
                "oldbalanceDest": 0.0,
                "newbalanceDest": bal,
                "isFraud": 1,
                "isFlaggedFraud": int(bal > FLAG_THRESHOLD),
            }
        )
        rows.append(
            {
                "step": step,
                "type": "CASH_OUT",
                "amount": bal,
                "nameOrig": mule,
                "oldbalanceOrg": bal,
                "newbalanceOrig": 0.0,
                "nameDest": agent,
                "oldbalanceDest": 0.0,
                "newbalanceDest": bal,
                "isFraud": 1,
                "isFlaggedFraud": 0,
            }
        )
    return pd.DataFrame(rows)


def _invalid_rows(rng: np.random.Generator, n: int) -> pd.DataFrame:
    """Copies of normal rows, each broken in one documented way."""
    base = _normal_rows(rng, n).reset_index(drop=True)
    for i in range(n):
        kind = i % 4
        if kind == 0:
            base.loc[i, "amount"] = -abs(base.loc[i, "amount"])  # negative amount
        elif kind == 1:
            base.loc[i, "step"] = 0  # step out of range
        elif kind == 2:
            base.loc[i, "type"] = "REFUND"  # unknown transaction type
        else:
            base.loc[i, "oldbalanceOrg"] = -1.0  # negative balance
    return base


def generate(seed: int = DEFAULT_SEED, n_rows: int = DEFAULT_ROWS) -> pd.DataFrame:
    n_normal = n_rows - 2 * N_FRAUD_PAIRS - N_INVALID
    if n_normal <= 0:
        raise ValueError(f"n_rows must exceed {2 * N_FRAUD_PAIRS + N_INVALID}")
    rng = np.random.default_rng(seed)
    df = pd.concat(
        [_normal_rows(rng, n_normal), _fraud_rows(rng, N_FRAUD_PAIRS), _invalid_rows(rng, N_INVALID)],
        ignore_index=True,
    )
    for col in ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"]:
        df[col] = df[col].astype("float64").round(2)
    for col in ["step", "isFraud", "isFlaggedFraud"]:
        df[col] = df[col].astype("int64")
    # Stable sort keeps each fraud TRANSFER directly before its CASH_OUT.
    df = df.sort_values("step", kind="stable").reset_index(drop=True)
    return df[COLUMNS]


def write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, float_format="%.2f", lineterminator="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    df = generate(args.seed, args.rows)
    write_csv(df, args.out)
    print(f"wrote {len(df)} rows ({int(df['isFraud'].sum())} fraud) to {args.out}")


if __name__ == "__main__":
    main()
