"""Temporal split (P1.3) on the synthetic fixture and on hand-made configs. Never touches real PaySim data."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from conftest import requires_parquet

from fraudlens.data import split
from fraudlens.data.split import Period, SplitConfig, SplitConfigError

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv"
CONFIG = REPO_ROOT / "configs" / "splits.yaml"


@pytest.fixture(scope="module")
def config() -> SplitConfig:
    return split.load_config(CONFIG)


@pytest.fixture(scope="module")
def fixture_df() -> pd.DataFrame:
    if not FIXTURE.exists():
        pytest.skip("fixture not generated (make fixture)")
    df = pd.read_csv(FIXTURE)
    # The fixture holds a few deliberately invalid rows with step 0; the split rejects them (tested below).
    return df[df["step"] >= 1].reset_index(drop=True)


@pytest.fixture(scope="module")
def parts(fixture_df, config) -> dict[str, pd.DataFrame]:
    return split.split_frame(fixture_df, config)


def test_config_matches_issue_6(config):
    assert [(p.name, p.start, p.end) for p in config.periods] == [
        ("train", 1, 400),
        ("calibration", 401, 500),
        ("test", 501, 600),
        ("later", 601, 743),
    ]
    assert config.split_column == "step"
    assert config.min_period_fraud == {"calibration": 300, "test": 300}


def test_no_step_in_two_periods(parts):
    step_sets = {name: set(part["step"]) for name, part in parts.items()}
    names = list(step_sets)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            assert not step_sets[a] & step_sets[b], (a, b)


def test_each_period_holds_only_its_steps(parts, config):
    for p in config.periods:
        steps = parts[p.name]["step"]
        assert len(steps) > 0, p.name
        assert steps.between(p.start, p.end).all(), p.name


def test_periods_in_time_order(parts, config):
    assert list(parts) == [p.name for p in config.periods]
    ordered = list(parts.values())
    for earlier, later in zip(ordered, ordered[1:], strict=False):
        assert earlier["step"].max() < later["step"].min()


def test_row_counts_add_up(parts, fixture_df):
    assert sum(len(p) for p in parts.values()) == len(fixture_df)
    assert sum(int(p["isFraud"].sum()) for p in parts.values()) == int(fixture_df["isFraud"].sum())
    combined = pd.concat(parts.values()).sort_index()
    pd.testing.assert_frame_equal(combined, fixture_df)


def test_row_order_is_preserved(parts):
    for part in parts.values():
        assert part.index.is_monotonic_increasing


def test_same_config_gives_same_split(fixture_df, config):
    first = split.split_frame(fixture_df, split.load_config(CONFIG))
    second = split.split_frame(fixture_df, config)
    for name in first:
        pd.testing.assert_frame_equal(first[name], second[name])


@requires_parquet
def test_written_parquet_round_trips(parts, config, tmp_path):
    paths = split.write_parts(parts, tmp_path)
    assert sorted(p.name for p in paths.values()) == sorted(f"{p.name}.parquet" for p in config.periods)
    for name, path in paths.items():
        pd.testing.assert_frame_equal(pd.read_parquet(path), parts[name].reset_index(drop=True))


@requires_parquet
def test_run_writes_files_and_summary(fixture_df, config, tmp_path):
    src = tmp_path / "fixture.parquet"
    fixture_df.to_parquet(src, index=False)
    summary, paths = split.run(src, tmp_path / "out", config)
    assert int(summary["rows"].sum()) == len(fixture_df)
    assert all(path.exists() for path in paths.values())
    assert "| **total** |" in split.format_summary(summary)


def test_summary_and_fraud_target(parts, config):
    summary = split.summarize(parts, config)
    assert list(summary.index) == ["train", "calibration", "test", "later"]
    assert (summary["fraud_rate"] == summary["fraud"] / summary["rows"]).all()
    # The fixture is tiny, so the 300-fraud target fails there and is reported for both periods.
    shortfalls = split.fraud_shortfalls(summary, config)
    assert [s.split(":")[0] for s in shortfalls] == ["calibration", "test"]


def test_rows_outside_every_period_are_rejected(config):
    df = pd.DataFrame({"step": [0, 1, 743, 744], "isFraud": [0, 0, 0, 0]})
    with pytest.raises(SplitConfigError, match="2 rows have step outside 1-743"):
        split.split_frame(df, config)


def test_missing_split_column_is_rejected(config):
    with pytest.raises(SplitConfigError, match="not in data"):
        split.split_frame(pd.DataFrame({"hour": [1]}), config)


def _periods(*spans: tuple[str, int, int]) -> tuple[Period, ...]:
    return tuple(Period(*s) for s in spans)


@pytest.mark.parametrize(
    ("periods", "message"),
    [
        (_periods(("a", 1, 10), ("b", 10, 20)), "overlap"),
        (_periods(("a", 1, 10), ("b", 5, 8)), "overlap"),
        (_periods(("a", 1, 10), ("b", 12, 20)), "gap between periods: steps 11-11"),
        (_periods(("b", 11, 20), ("a", 1, 10)), "out of order"),
        (_periods(("a", 10, 1)), "start 10 is after end 1"),
        (_periods(("a", 1, 10), ("a", 11, 20)), "duplicate period name"),
        (_periods(("a", 1.5, 10)), "must be integers"),
        (_periods(("", 1, 10)), "non-empty string"),
        ((), "at least one period"),
    ],
)
def test_invalid_periods_are_rejected(periods, message):
    with pytest.raises(SplitConfigError, match=message):
        SplitConfig(periods=periods)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (None, "must be a mapping"),
        ({"periods": "train"}, "must be a list"),
        ({"periods": [{"name": "a", "start": 1}]}, "exactly the keys"),
        ({"periods": [{"name": "a", "start": 1, "end": 5}], "min_period_fraud": {"test": 300}}, "unknown period"),
        ({"periods": [{"name": "a", "start": 1, "end": 5}], "min_period_fraud": {"a": -1}}, "non-negative"),
    ],
)
def test_invalid_raw_configs_are_rejected(raw, message):
    with pytest.raises(SplitConfigError, match=message):
        split.parse_config(raw)


def test_invalid_yaml_file_is_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "periods:\n  - {name: train, start: 1, end: 400}\n  - {name: test, start: 450, end: 600}\n", encoding="utf-8"
    )
    with pytest.raises(SplitConfigError, match="gap between periods: steps 401-449"):
        split.load_config(bad)


def test_cli_reports_missing_input(tmp_path, capsys):
    assert split.main(["--input", str(tmp_path / "nope.parquet"), "--output-dir", str(tmp_path)]) == 1
    assert "make data" in capsys.readouterr().err
