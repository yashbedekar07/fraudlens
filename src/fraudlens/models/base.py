"""What both risk models share: a fixed column list and one explanation format."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Every probability shown to a user carries this name. It is an estimate on simulated data, not an allegation.
ESTIMATE_NAME = "simulated risk estimate"
SEED = 42


@dataclass(frozen=True)
class Explanation:
    """Contributions in log-odds: `base + contributions.sum(axis=1) == raw score` for every row."""

    contributions: pd.DataFrame  # one column per feature
    base: np.ndarray

    def total(self) -> np.ndarray:
        return self.base + self.contributions.to_numpy().sum(axis=1)

    def top(self, row: object, n: int = 5) -> pd.Series:
        """The n contributions of one row (index label) with the largest size, sign kept."""
        values = self.contributions.loc[row]
        return values.reindex(values.abs().sort_values(ascending=False, kind="stable").index).head(n)


def check_columns(X: pd.DataFrame, features: tuple[str, ...]) -> None:
    if tuple(X.columns) != features:
        raise ValueError(f"model expects columns {list(features)}, got {list(X.columns)}")


def sigmoid(raw: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(raw, -500, 500)))
