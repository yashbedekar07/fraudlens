"""Turn raw scores into a "simulated risk estimate" (P2.5, issue #13).

Two methods: Platt (a straight line in log-odds) and isotonic (a rising step function). A calibrator can only be
fitted on rows of the calibration period; any other row raises SplitConfigError. Both keep the order of the
raw scores, but isotonic creates ties, so queues are always ranked by the raw score.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss

from fraudlens.data.split import SplitConfig, SplitConfigError, require_period
from fraudlens.models.base import ESTIMATE_NAME, sigmoid

METHODS = ("platt", "isotonic")


class _Platt:
    def fit(self, raw: np.ndarray, y: np.ndarray) -> _Platt:
        self.mean, self.scale = float(raw.mean()), float(raw.std()) or 1.0
        z = (raw - self.mean) / self.scale
        positives, negatives = int(y.sum()), int(len(y) - y.sum())
        # Platt's smoothed targets keep the fit finite when a score separates the classes perfectly.
        target = np.where(y == 1, (positives + 1) / (positives + 2), 1 / (negatives + 2))

        def loss(theta: np.ndarray) -> tuple[float, np.ndarray]:
            f = theta[0] * z + theta[1]
            gap = sigmoid(f) - target
            return float(np.mean(np.logaddexp(0, f) - target * f)), np.array([np.mean(gap * z), np.mean(gap)])

        prior = np.log((positives + 1) / (negatives + 1))
        found = minimize(loss, x0=[1.0, prior], jac=True, method="BFGS", options={"gtol": 1e-9, "maxiter": 1000})
        self.slope, self.intercept = map(float, found.x)
        if self.slope <= 0:
            raise ValueError("higher raw scores do not mean more fraud here; refusing to calibrate")
        return self

    def predict(self, raw: np.ndarray) -> np.ndarray:
        return sigmoid(self.slope * (raw - self.mean) / self.scale + self.intercept)


class RiskCalibrator:
    output_name = ESTIMATE_NAME

    def __init__(self, method: str) -> None:
        if method not in METHODS:
            raise ValueError(f"unknown calibration method {method!r}; use one of {METHODS}")
        self.method = method

    def fit(self, raw: np.ndarray, y: np.ndarray, steps: pd.Series, split: SplitConfig) -> RiskCalibrator:
        """`steps` is required, so rows from train, test or later cannot slip in."""
        raw, y = np.asarray(raw, dtype=float), np.asarray(y)
        if not len(raw) == len(y) == len(steps):
            raise ValueError("raw scores, labels and steps must have the same length")
        require_period(steps, split, "calibration")
        if y.min() == y.max():
            raise ValueError("calibration needs both fraud and legitimate rows")
        self.steps = (int(np.min(steps)), int(np.max(steps)))
        self._map = (
            _Platt() if self.method == "platt" else IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip")
        ).fit(raw, y)
        return self

    def estimate(self, raw: np.ndarray) -> np.ndarray:
        """The simulated risk estimate, between 0 and 1. It is not a statement about a person."""
        return np.asarray(self._map.predict(np.asarray(raw, dtype=float)))


def choose_method(
    raw: np.ndarray, y: np.ndarray, steps: pd.Series, split: SplitConfig, fit_until: int
) -> tuple[str, dict[str, float]]:
    """Fit both methods on calibration steps up to `fit_until`, pick the lower Brier score on the steps after it."""
    raw, y, steps = np.asarray(raw), np.asarray(y), np.asarray(steps)
    period = require_period(steps, split, "calibration")
    if not period.start <= fit_until < period.end:
        raise SplitConfigError(f"fit_until {fit_until} must leave steps on both sides of {period.start}-{period.end}")
    first = steps <= fit_until
    brier = {}
    for method in METHODS:
        calibrator = RiskCalibrator(method).fit(raw[first], y[first], steps[first], split)
        brier[method] = float(brier_score_loss(y[~first], calibrator.estimate(raw[~first])))
    return min(METHODS, key=lambda m: brier[m]), brier
