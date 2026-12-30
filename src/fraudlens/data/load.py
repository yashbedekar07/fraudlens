"""Load the PaySim timeline up to a chosen step, so model selection never reads the test period."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from fraudlens.data.split import DEFAULT_INPUT, SplitConfig, SplitConfigError


def load_until(last_period: str, split: SplitConfig, path: Path = DEFAULT_INPUT) -> pd.DataFrame:
    """All rows from the first step to the end of `last_period`; later rows are never read into memory.

    Starts at the first step on purpose: history features need the full past.
    """
    period = next((p for p in split.periods if p.name == last_period), None)
    if period is None:
        raise SplitConfigError(f"unknown period {last_period!r}")
    df = pd.read_parquet(path, filters=[(split.split_column, "<=", period.end)])
    return df.reset_index(drop=True)
