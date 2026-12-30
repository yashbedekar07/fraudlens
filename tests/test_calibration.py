"""Calibration (P2.5): fitted on the calibration period only, keeps the order. Made-up scores only."""

from __future__ import annotations

import numpy as np
import pytest

from fraudlens.data.split import SplitConfigError, load_config
from fraudlens.models.calibration import METHODS, RiskCalibrator, choose_method

SPLIT = load_config()


@pytest.fixture(scope="module")
def scores() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """True log-odds are 0.5 * raw - 3, so the raw score itself is badly calibrated."""
    rng = np.random.default_rng(3)
    raw = rng.normal(0, 4, 20_000)
    y = (rng.random(len(raw)) < 1 / (1 + np.exp(-(0.5 * raw - 3)))).astype(int)
    return raw, y, rng.integers(401, 501, len(raw))


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("step", [1, 400, 501, 600, 601, 743])
def test_rows_outside_the_calibration_period_are_refused(scores, method, step):
    raw, y, steps = scores
    steps = steps.copy()
    steps[7] = step  # one wrong row is enough
    with pytest.raises(SplitConfigError, match="outside the calibration period"):
        RiskCalibrator(method).fit(raw, y, steps, SPLIT)
    with pytest.raises(SplitConfigError, match="outside the calibration period"):
        choose_method(raw, y, steps, SPLIT, fit_until=450)


@pytest.mark.parametrize("method", METHODS)
def test_estimates_are_calibrated_and_keep_the_order(scores, method):
    raw, y, steps = scores
    calibrator = RiskCalibrator(method).fit(raw, y, steps, SPLIT)
    p = calibrator.estimate(raw)
    assert ((p >= 0) & (p <= 1)).all()
    assert (np.diff(p[np.argsort(raw)]) >= 0).all()
    assert p.mean() == pytest.approx(y.mean(), abs=0.002)
    truth = 1 / (1 + np.exp(-(0.5 * raw - 3)))
    assert np.abs(p - truth).mean() < 0.02
    assert (400 < calibrator.steps[0]) and (calibrator.steps[1] <= 500)
    assert ((calibrator.estimate([-1e6, 1e6]) >= 0) & (calibrator.estimate([-1e6, 1e6]) <= 1)).all()


def test_choice_uses_the_lower_brier_score(scores):
    raw, y, steps = scores
    method, brier = choose_method(raw, y, steps, SPLIT, fit_until=450)
    assert set(brier) == set(METHODS)
    assert brier[method] == min(brier.values())
    with pytest.raises(SplitConfigError, match="both sides"):
        choose_method(raw, y, steps, SPLIT, fit_until=500)


def test_perfect_separation_stays_finite():
    raw = np.r_[np.full(50, -1.0), np.full(50, 1.0)]
    y = (raw > 0).astype(int)
    p = RiskCalibrator("platt").fit(raw, y, np.full(100, 450), SPLIT).estimate(raw)
    assert np.isfinite(p).all() and p[-1] > 0.9 and p[0] < 0.1


def test_bad_input_is_refused(scores):
    raw, y, steps = scores
    with pytest.raises(ValueError, match="unknown calibration method"):
        RiskCalibrator("magic")
    with pytest.raises(ValueError, match="both fraud"):
        RiskCalibrator("platt").fit(raw, np.zeros(len(raw), int), steps, SPLIT)
    with pytest.raises(ValueError, match="refusing"):
        RiskCalibrator("platt").fit(-raw, y, steps, SPLIT)


def test_output_is_named_simulated_risk_estimate():
    assert RiskCalibrator("isotonic").output_name == "simulated risk estimate"
