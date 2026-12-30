"""Model 1: logistic regression (P2.2, issue #10).

Pipeline: long-tailed amounts, balances and counts go through log(1 + x), all numbers are standardised on the
training rows, and `type` is one-hot encoded. Explanation per row = coefficient * standardised value.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from fraudlens.models.base import Explanation, check_columns, sigmoid

# `amount` is not here: the feature `log_amount` already is its logarithm.
LOG_COLUMNS = {
    "oldbalanceOrg",
    "oldbalanceDest",
    "amount_to_oldbalance_org",
    "dest_prior_txn_count_24h",
    "dest_prior_amount_24h",
    "newbalanceOrig",  # leakage experiment only; the feature builder refuses these two
    "newbalanceDest",
}


class LogisticModel:
    def __init__(self, class_weight: str | None = None) -> None:
        if class_weight not in (None, "balanced"):
            raise ValueError(f"class_weight must be None or 'balanced', got {class_weight!r}")
        self.class_weight = class_weight

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> LogisticModel:
        self.features = tuple(X.columns)
        categories = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
        logs = [c for c in X.columns if c in LOG_COLUMNS]
        plain = [c for c in X.columns if c not in categories and c not in logs]
        log_scale = make_pipeline(FunctionTransformer(np.log1p, feature_names_out="one-to-one"), StandardScaler())
        prepare = ColumnTransformer(
            [
                ("log", log_scale, logs),
                ("plain", StandardScaler(), plain),
                ("type", OneHotEncoder(categories=[list(X[c].cat.categories) for c in categories]), categories),
            ],
            sparse_threshold=0,
            verbose_feature_names_out=False,
        )
        # newton-cholesky: exact and deterministic (no random numbers), and fast for many rows and few columns.
        model = LogisticRegression(class_weight=self.class_weight, solver="newton-cholesky", max_iter=200)
        self.pipeline = Pipeline([("prepare", prepare), ("model", model)]).fit(X, np.asarray(y))
        # Which original feature each prepared column belongs to; the one-hot columns all belong to `type`.
        one_hot = [c for c in categories for _ in X[c].cat.categories]
        self._owner = np.array([*logs, *plain, *one_hot])
        return self

    def raw_score(self, X: pd.DataFrame) -> np.ndarray:
        """Log-odds."""
        check_columns(X, self.features)
        return self.pipeline.decision_function(X)

    def probability(self, X: pd.DataFrame) -> np.ndarray:
        return sigmoid(self.raw_score(X))

    def explain(self, X: pd.DataFrame) -> Explanation:
        check_columns(X, self.features)
        model = self.pipeline.named_steps["model"]
        parts = self.pipeline.named_steps["prepare"].transform(X) * model.coef_[0]
        columns = {f: parts[:, self._owner == f].sum(axis=1) for f in self.features}
        return Explanation(pd.DataFrame(columns, index=X.index), np.full(len(X), model.intercept_[0]))
