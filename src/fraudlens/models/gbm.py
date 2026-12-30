"""Model 2: LightGBM (P2.3, issue #11). CPU only, seeded and deterministic.

Explanations are TreeSHAP values from LightGBM itself (`pred_contrib`). Contributions plus the base value
equal the raw score (log-odds) of every row.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from fraudlens.models.base import SEED, Explanation, check_columns, sigmoid

try:
    import lightgbm as lgb
except OSError as e:  # the system library is missing, not the Python package
    if "libgomp" not in str(e):
        raise
    raise ImportError("LightGBM needs the system library libgomp. In Ubuntu: sudo apt install -y libgomp1") from e

FIXED_PARAMS = {
    "objective": "binary",
    "device_type": "cpu",
    "seed": SEED,
    "deterministic": True,
    "force_row_wise": True,
    "feature_pre_filter": False,
    "verbosity": -1,
}


def to_matrix(X: pd.DataFrame) -> np.ndarray:
    """Numbers only: categories become their fixed position in the registry's category list."""
    columns = [X[c].cat.codes if isinstance(X[c].dtype, pd.CategoricalDtype) else X[c] for c in X.columns]
    return np.column_stack([np.asarray(c, dtype=np.float64) for c in columns])


def categorical_positions(X: pd.DataFrame) -> list[int]:
    return [i for i, c in enumerate(X.columns) if isinstance(X[c].dtype, pd.CategoricalDtype)]


class GbmModel:
    def __init__(self, params: Mapping[str, float], num_rounds: int, num_threads: int = 0) -> None:
        clash = set(params) & set(FIXED_PARAMS)
        if clash:
            raise ValueError(f"these parameters are fixed: {sorted(clash)}")
        self.params, self.num_rounds, self.num_threads = dict(params), int(num_rounds), int(num_threads)

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> GbmModel:
        self.features = tuple(X.columns)
        params = {**FIXED_PARAMS, **self.params, "num_threads": self.num_threads}
        data = lgb.Dataset(
            to_matrix(X),
            label=np.asarray(y),
            feature_name=list(X.columns),
            categorical_feature=categorical_positions(X),
            params=params,
        )
        self.booster = lgb.train(params, data, num_boost_round=self.num_rounds)
        return self

    def raw_score(self, X: pd.DataFrame) -> np.ndarray:
        """Log-odds."""
        check_columns(X, self.features)
        return self.booster.predict(to_matrix(X), raw_score=True)

    def probability(self, X: pd.DataFrame) -> np.ndarray:
        return sigmoid(self.raw_score(X))

    def explain(self, X: pd.DataFrame) -> Explanation:
        check_columns(X, self.features)
        values = self.booster.predict(to_matrix(X), pred_contrib=True)
        return Explanation(pd.DataFrame(values[:, :-1], columns=list(self.features), index=X.index), values[:, -1])
