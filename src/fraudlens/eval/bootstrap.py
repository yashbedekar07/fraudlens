"""95% intervals by resampling blocks of steps (P2.6, issue #14).

The test period covers only about 4 days, too few to resample whole days. We cut it into short blocks of
neighbouring steps and draw blocks with replacement. Limitation: blocks from the same few days are not fully
independent, so the intervals describe this short simulated period and are probably too narrow.

The alerts are chosen once on the real period and then resampled; the daily queue is not rebuilt per draw.
"""

from __future__ import annotations

import numpy as np

from fraudlens.data.split import Period


def block_ids(steps: np.ndarray, period: Period, block_steps: int) -> np.ndarray:
    if block_steps < 1:
        raise ValueError("block_steps must be at least 1")
    return (np.asarray(steps) - period.start) // block_steps


def draw_blocks(period: Period, block_steps: int, draws: int, seed: int) -> np.ndarray:
    """How often each block is used in each draw, shape (draws, blocks). Same seed, same draws for every model."""
    blocks = int((period.end - period.start) // block_steps) + 1
    rng = np.random.default_rng(seed)
    return rng.multinomial(blocks, np.full(blocks, 1 / blocks), size=draws)


def block_sums(values: np.ndarray, ids: np.ndarray, blocks: int) -> np.ndarray:
    return np.bincount(ids, weights=np.asarray(values, dtype=float), minlength=blocks)


def interval(values: np.ndarray, level: float = 0.95) -> tuple[float, float]:
    """Percentile interval."""
    tail = (1 - level) / 2
    low, high = np.quantile(np.asarray(values, dtype=float), [tail, 1 - tail])
    return float(low), float(high)
