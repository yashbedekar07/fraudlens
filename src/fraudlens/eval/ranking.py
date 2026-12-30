"""One shared order for the review queue, so every model breaks ties in the same way."""

from __future__ import annotations

import numpy as np


def rank_order(score: np.ndarray, amount: np.ndarray) -> np.ndarray:
    """Row positions from first to last in the queue.

    Highest score first. Equal scores: larger amount first. Still equal: the earlier row first (PaySim rows
    are in time order). The result never depends on the sort algorithm.
    """
    score, amount = np.asarray(score, dtype=float), np.asarray(amount, dtype=float)
    if score.shape != amount.shape or score.ndim != 1:
        raise ValueError(f"score and amount must be 1-d and equally long, got {score.shape} and {amount.shape}")
    if not (np.isfinite(score).all() and np.isfinite(amount).all()):
        raise ValueError("scores and amounts must be finite")
    return np.lexsort((np.arange(len(score)), -amount, -score))
