"""Temporal split of PaySim by `step` (P1.3, issue #6).

    python -m fraudlens.data.split                       # data/processed/paysim.parquet -> 4 period files
    python -m fraudlens.data.split --input x.parquet --output-dir out/ --config configs/splits.yaml

Rows are assigned to periods by `step` only and keep their input order: nothing is shuffled or sampled.
The config must list contiguous periods in time order (no gaps, no overlap), and every row's step must
fall in one of them; anything else fails with a SplitConfigError. Boundaries and rationale: docs/split.md.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "configs" / "splits.yaml"
DEFAULT_INPUT = REPO_ROOT / "data" / "processed" / "paysim.parquet"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "processed"
LABEL = "isFraud"


class SplitConfigError(ValueError):
    """The split config is invalid, or the data does not fit it."""


@dataclass(frozen=True)
class Period:
    name: str
    start: int  # inclusive
    end: int  # inclusive


@dataclass(frozen=True)
class SplitConfig:
    periods: tuple[Period, ...]
    split_column: str = "step"
    min_period_fraud: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_periods(self.periods)
        names = {p.name for p in self.periods}
        for name, minimum in self.min_period_fraud.items():
            if name not in names:
                raise SplitConfigError(f"min_period_fraud names unknown period {name!r}; periods: {sorted(names)}")
            if not _is_int(minimum) or minimum < 0:
                raise SplitConfigError(f"min_period_fraud[{name!r}] must be a non-negative integer, got {minimum!r}")


def _is_int(x: object) -> bool:
    return isinstance(x, int | np.integer) and not isinstance(x, bool)


def validate_periods(periods: tuple[Period, ...] | list[Period]) -> None:
    """Raise SplitConfigError unless periods are non-empty, in time order, contiguous and non-overlapping."""
    if not periods:
        raise SplitConfigError("at least one period is required")
    seen: set[str] = set()
    for p in periods:
        if not isinstance(p.name, str) or not p.name:
            raise SplitConfigError(f"period name must be a non-empty string, got {p.name!r}")
        if p.name in seen:
            raise SplitConfigError(f"duplicate period name {p.name!r}")
        seen.add(p.name)
        if not (_is_int(p.start) and _is_int(p.end)):
            raise SplitConfigError(f"period {p.name!r}: start and end must be integers, got {p.start!r}, {p.end!r}")
        if p.start > p.end:
            raise SplitConfigError(f"period {p.name!r}: start {p.start} is after end {p.end}")
    for prev, cur in zip(periods, periods[1:], strict=False):
        if cur.start < prev.start:
            raise SplitConfigError(
                f"periods out of order: {cur.name!r} ({cur.start}-{cur.end}) starts before "
                f"{prev.name!r} ({prev.start}-{prev.end}); list periods in time order"
            )
        if cur.start <= prev.end:
            raise SplitConfigError(
                f"periods overlap: {prev.name!r} ({prev.start}-{prev.end}) and {cur.name!r} ({cur.start}-{cur.end}) "
                f"share steps {cur.start}-{min(prev.end, cur.end)}"
            )
        if cur.start > prev.end + 1:
            raise SplitConfigError(
                f"gap between periods: steps {prev.end + 1}-{cur.start - 1} fall between "
                f"{prev.name!r} (ends {prev.end}) and {cur.name!r} (starts {cur.start})"
            )


def parse_config(raw: object) -> SplitConfig:
    """Build a validated SplitConfig from the parsed YAML mapping."""
    if not isinstance(raw, dict) or "periods" not in raw:
        raise SplitConfigError("config must be a mapping with a 'periods' list")
    items = raw["periods"]
    if not isinstance(items, list):
        raise SplitConfigError("'periods' must be a list")
    periods = []
    for i, item in enumerate(items):
        if not isinstance(item, dict) or set(item) != {"name", "start", "end"}:
            raise SplitConfigError(f"period #{i + 1} must have exactly the keys name, start, end; got {item!r}")
        periods.append(Period(item["name"], item["start"], item["end"]))
    return SplitConfig(
        periods=tuple(periods),
        split_column=raw.get("split_column", "step"),
        min_period_fraud=dict(raw.get("min_period_fraud") or {}),
    )


def load_config(path: Path = DEFAULT_CONFIG) -> SplitConfig:
    with open(path, encoding="utf-8") as f:
        return parse_config(yaml.safe_load(f))


def assign_periods(steps: pd.Series, config: SplitConfig) -> np.ndarray:
    """Index of the period each row belongs to. Fails if any step is outside every period."""
    values = steps.to_numpy()
    if steps.isna().any():
        raise SplitConfigError(f"{int(steps.isna().sum())} rows have no {config.split_column}")
    starts = np.array([p.start for p in config.periods])
    idx = np.searchsorted(starts, values, side="right") - 1
    ends = np.array([p.end for p in config.periods])
    outside = (idx < 0) | (values > ends[np.clip(idx, 0, None)])
    if outside.any():
        bad = np.unique(values[outside])
        first, last = config.periods[0].start, config.periods[-1].end
        raise SplitConfigError(
            f"{int(outside.sum())} rows have {config.split_column} outside {first}-{last} "
            f"(values: {bad[:10].tolist()}{' ...' if len(bad) > 10 else ''}); fix the data or the config"
        )
    return idx


def require_period(steps: pd.Series, config: SplitConfig, name: str) -> Period:
    """Raise SplitConfigError unless every step lies in the named period. Used to keep fitting code honest."""
    period = next((p for p in config.periods if p.name == name), None)
    if period is None:
        raise SplitConfigError(f"unknown period {name!r}; periods: {[p.name for p in config.periods]}")
    values = np.asarray(steps)
    if len(values) == 0:
        raise SplitConfigError(f"no rows for period {name!r}")
    outside = ~((values >= period.start) & (values <= period.end))
    if outside.any():
        raise SplitConfigError(
            f"{int(outside.sum())} rows are outside the {name} period (steps {period.start}-{period.end}); "
            f"found steps {values[outside].min()}-{values[outside].max()}"
        )
    return period


def split_frame(df: pd.DataFrame, config: SplitConfig) -> dict[str, pd.DataFrame]:
    """Split df into one frame per period, in config order. Row order inside each period is preserved."""
    if config.split_column not in df.columns:
        raise SplitConfigError(f"split column {config.split_column!r} not in data")
    idx = assign_periods(df[config.split_column], config)
    return {p.name: df[idx == i] for i, p in enumerate(config.periods)}


def summarize(parts: dict[str, pd.DataFrame], config: SplitConfig) -> pd.DataFrame:
    """Rows, frauds and fraud rate per period."""
    rows = []
    for p in config.periods:
        part = parts[p.name]
        n, fraud = len(part), int(part[LABEL].sum()) if LABEL in part else 0
        rows.append(
            {
                "period": p.name,
                "steps": f"{p.start}-{p.end}",
                "rows": n,
                "fraud": fraud,
                "fraud_rate": fraud / n if n else 0.0,
            }
        )
    return pd.DataFrame(rows).set_index("period")


def fraud_shortfalls(summary: pd.DataFrame, config: SplitConfig) -> list[str]:
    """Messages for each period with fewer frauds than config.min_period_fraud requires."""
    return [
        f"{name}: {int(summary.loc[name, 'fraud'])} frauds < required {minimum}"
        for name, minimum in config.min_period_fraud.items()
        if summary.loc[name, "fraud"] < minimum
    ]


def write_parts(parts: dict[str, pd.DataFrame], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, part in parts.items():
        path = out_dir / f"{name}.parquet"
        part.to_parquet(path, engine="pyarrow", compression="zstd", index=False)
        paths[name] = path
    return paths


def format_summary(summary: pd.DataFrame) -> str:
    lines = ["| period | steps | rows | fraud | fraud_rate |", "|---|---|---|---|---|"]
    for name, r in summary.iterrows():
        lines.append(f"| {name} | {r['steps']} | {r['rows']:,} | {r['fraud']:,} | {r['fraud_rate']:.3%} |")
    total_rows, total_fraud = int(summary["rows"].sum()), int(summary["fraud"].sum())
    rate = total_fraud / total_rows if total_rows else 0.0
    lines.append(f"| **total** | | {total_rows:,} | {total_fraud:,} | {rate:.3%} |")
    return "\n".join(lines)


def run(input_path: Path, out_dir: Path, config: SplitConfig) -> tuple[pd.DataFrame, dict[str, Path]]:
    df = pd.read_parquet(input_path)
    parts = split_frame(df, config)
    summary = summarize(parts, config)
    if int(summary["rows"].sum()) != len(df):
        raise SplitConfigError(f"split lost rows: {int(summary['rows'].sum())} of {len(df)}")
    return summary, write_parts(parts, out_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args(argv)
    if not args.input.exists():
        print(f"{args.input} not found; run `make data` first", file=sys.stderr)
        return 1
    try:
        config = load_config(args.config)
        summary, paths = run(args.input, args.output_dir, config)
    except SplitConfigError as e:
        print(f"split failed: {e}", file=sys.stderr)
        return 1
    except ImportError as e:  # e.g. pyarrow's Parquet DLL blocked by Windows Application Control
        print(f"split failed: cannot read or write Parquet on this machine ({e})", file=sys.stderr)
        return 1
    print(format_summary(summary))
    for name, path in paths.items():
        print(f"wrote {name:<12} {path}")
    shortfalls = fraud_shortfalls(summary, config)
    if shortfalls:
        print("fraud target not met: " + "; ".join(shortfalls), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
