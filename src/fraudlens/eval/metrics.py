"""Precision-recall metrics for rare fraud (P2.6, issue #14). ROC-AUC is only a secondary number."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve, roc_auc_score

from fraudlens.data.split import LABEL, SplitConfig, split_frame, summarize


class RankedLabels:
    """Labels sorted by score once, so weighted metrics are cheap to repeat (used by the bootstrap)."""

    def __init__(self, y: np.ndarray, score: np.ndarray) -> None:
        y, score = np.asarray(y), np.asarray(score, dtype=float)
        if y.shape != score.shape or not np.isfinite(score).all():
            raise ValueError("labels and finite scores of the same length are required")
        self.order = np.argsort(-score, kind="stable")
        self._y = y[self.order].astype(float)
        ordered = score[self.order]
        # Rows with equal scores enter the curve together.
        self._ends = np.flatnonzero(np.r_[ordered[1:] != ordered[:-1], True])

    def curve(self, weight: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """(precision, recall) after each distinct score, from the highest score down."""
        w = np.ones(len(self._y)) if weight is None else np.asarray(weight, dtype=float)[self.order]
        caught = np.cumsum(w * self._y)[self._ends]
        alerts = np.cumsum(w)[self._ends]
        if caught[-1] == 0:
            raise ValueError("no fraud in this sample")
        precision = np.divide(caught, alerts, out=np.ones_like(caught), where=alerts > 0)
        return precision, caught / caught[-1]

    def pr_auc(self, weight: np.ndarray | None = None) -> float:
        """Average precision: the sum of precision * gain in recall."""
        return self.summary((), weight)[0]

    def recall_at_precision(self, target: float, weight: np.ndarray | None = None) -> float:
        """Highest recall at any cut-off with at least this precision; 0 if the precision is never reached."""
        return self.summary((target,), weight)[1]

    def summary(self, targets: Sequence[float], weight: np.ndarray | None = None) -> list[float]:
        """[PR-AUC, recall at each target precision] from one pass over the curve."""
        precision, recall = self.curve(weight)
        pr_auc = float(np.sum(np.diff(recall, prepend=0.0) * precision))
        return [pr_auc, *(float(np.max(recall[precision >= t], initial=0.0)) for t in targets)]


def pr_curve(y: np.ndarray, score: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    precision, recall, _ = precision_recall_curve(y, score)
    return precision, recall


def roc_auc(y: np.ndarray, score: np.ndarray) -> float:
    return float(roc_auc_score(y, score))


def brier(y: np.ndarray, estimate: np.ndarray) -> float:
    return float(np.mean((np.asarray(estimate) - np.asarray(y)) ** 2))


def weights_for_prevalence(y: np.ndarray, prevalence: float) -> np.ndarray:
    """Row weights that make fraud exactly this common, to compare periods with different fraud rates."""
    y = np.asarray(y)
    positives, negatives = y.sum(), len(y) - y.sum()
    if not 0 < prevalence < 1 or positives == 0 or negatives == 0:
        raise ValueError("needs both classes and a prevalence between 0 and 1")
    return np.where(y == 1, 1.0, positives * (1 - prevalence) / (prevalence * negatives))


def reliability_table(y: np.ndarray, estimate: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Mean estimate and real fraud share in groups of similar estimates.

    Groups are equally wide in log-odds between 0.0001 and 0.9999, because almost all estimates are tiny.
    """
    y, estimate = np.asarray(y), np.asarray(estimate, dtype=float)
    limit = np.log(0.9999 / 0.0001)
    clipped = np.clip(estimate, 0.0001, 0.9999)
    group = np.digitize(np.log(clipped / (1 - clipped)), np.linspace(-limit, limit, bins + 1)[1:-1])
    table = pd.DataFrame({"group": group, "estimate": estimate, "fraud": y}).groupby("group")
    return table.agg(rows=("fraud", "size"), estimate=("estimate", "mean"), fraud_share=("fraud", "mean")).reset_index()


def class_balance(df: pd.DataFrame, split: SplitConfig) -> pd.DataFrame:
    """Rows, frauds and fraud rate per period (periods without rows are left out)."""
    table = summarize(split_frame(df[[split.split_column, LABEL]], split), split)
    return table[table["rows"] > 0]
