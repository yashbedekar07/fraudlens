"""Leakage tests (P1.5, issue #8): nothing from after the decision may reach the model. Synthetic data only."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from fraudlens.data.split import load_config, split_frame
from fraudlens.features import builder
from fraudlens.features.builder import FeatureAvailabilityError

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from paysim_schema import invalid_mask  # noqa: E402

REGISTRY = builder.load_registry()
# Written out on purpose: the tests must fail if someone relabels one of these in the registry.
MASKED = ["newbalanceOrig", "newbalanceDest", "isFlaggedFraud", "isFraud"]
HISTORY = [f.name for f in REGISTRY.fields.values() if f.is_history]


@pytest.fixture(scope="module")
def fixture_df() -> pd.DataFrame:
    df = pd.read_csv(REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv")
    return df[~invalid_mask(df)].reset_index(drop=True)


# ----------------------------------------------------------------------------- 1. only pre_event columns
@pytest.mark.parametrize("name", list(REGISTRY.feature_sets))
def test_model_columns_are_pre_event_only(fixture_df, name):
    columns = set(builder.build_features(fixture_df, name).X.columns)
    assert columns
    assert columns <= {f.name for f in REGISTRY.fields.values() if f.availability == "pre_event"}
    assert not columns & {*MASKED, "step", "nameOrig", "nameDest"}


@pytest.mark.parametrize("masked", MASKED)
def test_masked_fields_are_always_refused(fixture_df, masked):
    for request in ([masked], ["amount", masked], [masked, *REGISTRY.feature_sets["with_drain"]]):
        with pytest.raises(FeatureAvailabilityError, match="masked"):
            builder.build_features(fixture_df, request)
        with pytest.raises(FeatureAvailabilityError, match="masked"):
            builder.build_periods(fixture_df, request)


@pytest.mark.parametrize("name", ["step", "nameOrig", "nameDest", "not_a_field"])
def test_ids_time_key_and_unknown_fields_are_refused(fixture_df, name):
    with pytest.raises(FeatureAvailabilityError):
        builder.build_features(fixture_df, [name])


def test_masked_columns_do_not_influence_any_feature(fixture_df):
    expected = builder.build_features(fixture_df).X
    changed = fixture_df.assign(newbalanceOrig=-1.0, newbalanceDest=9e9, isFlaggedFraud=1, isFraud=1)
    pd.testing.assert_frame_equal(builder.build_features(changed).X, expected)
    pd.testing.assert_frame_equal(builder.build_features(fixture_df.drop(columns=MASKED)).X, expected)


# ----------------------------------------------------------------------------- 2. history uses the past only
def _rows(min_step: int, max_step: int, **size) -> st.SearchStrategy[list[tuple]]:
    """Few accounts and few steps, so repeats, ties and window edges are common."""
    amount = st.integers(0, 10**9).map(lambda cents: cents / 100)
    return st.lists(st.tuples(st.integers(min_step, max_step), st.sampled_from("ABC"), amount), **size)


def _frame(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["step", "nameDest", "amount"])
    return df.assign(type="TRANSFER", nameOrig="C1", oldbalanceOrg=1.0, oldbalanceDest=1.0)


@settings(max_examples=300, deadline=None)
@given(data=st.data())
def test_history_never_depends_on_the_same_or_a_later_step(data):
    s = data.draw(st.integers(2, 60), label="s")
    past = data.draw(_rows(max(1, s - 30), s - 1, max_size=15), label="rows before s")
    probes = data.draw(_rows(s, s, min_size=1, max_size=4), label="rows at s")
    future = data.draw(_rows(s, s + 30, max_size=10), label="other rows from s on")
    # Everything from step s on is altered: other rows are replaced, and the probes get new amounts.
    new_amounts = data.draw(st.lists(st.just(0.0) | st.just(123.45), min_size=len(probes), max_size=len(probes)))
    new_probes = [(step, dest, amount) for (step, dest, _), amount in zip(probes, new_amounts, strict=True)]
    new_future = data.draw(_rows(s, s + 30, max_size=10), label="replacement rows")

    n = len(probes)
    before = builder.build_features(_frame([*probes, *past, *future]), HISTORY).X.head(n)
    after = builder.build_features(_frame([*new_probes, *past, *new_future]), HISTORY).X.head(n)
    pd.testing.assert_frame_equal(before, after, check_exact=True)


def test_history_features_exist_and_end_before_the_current_step():
    assert {name: REGISTRY.fields[name].window for name in HISTORY} == {
        "dest_prior_txn_count_24h": (-24, -1),
        "dest_prior_amount_24h": (-24, -1),
        "dest_seen_before": (None, -1),
    }


# ----------------------------------------------------------------------------- 3. periods do not share steps
def test_no_step_appears_in_two_periods(fixture_df):
    parts = builder.build_periods(fixture_df)
    raw = split_frame(fixture_df, load_config())
    steps = {name: set(fixture_df.loc[m.X.index, "step"]) for name, m in parts.items()}
    assert list(steps) == ["train", "calibration", "test", "later"]
    names = list(steps)
    for i, a in enumerate(names):
        assert parts[a].X.index.equals(raw[a].index)
        for b in names[i + 1 :]:
            assert max(steps[a]) < min(steps[b]), (a, b)
    assert sum(len(m.X) for m in parts.values()) == len(fixture_df)
