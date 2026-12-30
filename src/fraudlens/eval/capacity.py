"""What a team that can review k cases per day would catch (P2.6, issue #14).

A day is 24 steps (steps 1-24 are day 0). Each day the k highest-ranked transactions become alerts. Periods can
start or end in the middle of a day; then the capacity is scaled to the hours that belong to the period.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from fraudlens.data.split import Period
from fraudlens.eval.ranking import rank_order

STEPS_PER_DAY = 24


def day_of(steps: np.ndarray) -> np.ndarray:
    return (np.asarray(steps) - 1) // STEPS_PER_DAY


def capacity_per_day(period: Period, per_day: int) -> dict[int, int]:
    """Alerts allowed on each day of the period, scaled for incomplete days (halves round up)."""
    if per_day <= 0:
        raise ValueError(f"capacity must be positive, got {per_day}")
    days, hours = np.unique(day_of(np.arange(period.start, period.end + 1)), return_counts=True)
    return {int(d): int(np.floor(per_day * h / STEPS_PER_DAY + 0.5)) for d, h in zip(days, hours, strict=True)}


def select_alerts(
    score: np.ndarray,
    amount: np.ndarray,
    steps: np.ndarray,
    period: Period,
    per_day: int,
    alertable: np.ndarray | None = None,
) -> np.ndarray:
    """True for the rows that would be reviewed. `alertable` excludes rows a rule does not flag at all."""
    steps = np.asarray(steps)
    if ((steps < period.start) | (steps > period.end)).any():
        raise ValueError(f"rows outside {period.name} ({period.start}-{period.end})")
    order = rank_order(score, amount)
    if alertable is not None:
        order = order[np.asarray(alertable)[order]]
    days = day_of(steps)[order]
    chosen = np.zeros(len(steps), dtype=bool)
    for day, k in capacity_per_day(period, per_day).items():
        chosen[order[days == day][:k]] = True
    return chosen


@dataclass(frozen=True)
class CapacityResult:
    capacity: int  # reviews available in the whole period
    alerts: int
    frauds: int
    caught: int
    precision: float
    recall: float
    best_recall: float  # recall of a perfect ranking at this capacity
    caught_amount: float
    fraud_amount: float

    @property
    def false_alerts(self) -> int:
        return self.alerts - self.caught

    @property
    def missed_amount(self) -> float:
        return self.fraud_amount - self.caught_amount

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def capacity_result(
    y: np.ndarray, amount: np.ndarray, steps: np.ndarray, alerts: np.ndarray, period: Period, per_day: int
) -> CapacityResult:
    y, amount, alerts = np.asarray(y) == 1, np.asarray(amount, dtype=float), np.asarray(alerts, dtype=bool)
    allowed = capacity_per_day(period, per_day)
    fraud_days = day_of(steps)[y]
    frauds, caught = int(y.sum()), int((y & alerts).sum())
    if frauds == 0:
        raise ValueError("no fraud in this period")
    reachable = sum(min(k, int((fraud_days == d).sum())) for d, k in allowed.items())
    return CapacityResult(
        capacity=sum(allowed.values()),
        alerts=int(alerts.sum()),
        frauds=frauds,
        caught=caught,
        precision=caught / int(alerts.sum()) if alerts.any() else 0.0,
        recall=caught / frauds,
        best_recall=reachable / frauds,
        caught_amount=float(amount[y & alerts].sum()),
        fraud_amount=float(amount[y].sum()),
    )
