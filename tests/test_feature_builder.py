"""Feature registry and builder (P1.4): values, provenance and registry validation. Synthetic data only."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from fraudlens.features import builder
from fraudlens.features.builder import FeatureAvailabilityError, RegistryError

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from paysim_schema import COLUMNS, invalid_mask  # noqa: E402

RAW = yaml.safe_load(builder.DEFAULT_REGISTRY.read_text(encoding="utf-8"))
HISTORY = ["dest_prior_txn_count_24h", "dest_prior_amount_24h", "dest_seen_before"]


@pytest.fixture(scope="module")
def registry() -> builder.Registry:
    return builder.load_registry()


@pytest.fixture(scope="module")
def fixture_df() -> pd.DataFrame:
    df = pd.read_csv(REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv")
    return df[~invalid_mask(df)].reset_index(drop=True)


def _frame(rows: list[tuple], columns=("step", "nameDest", "amount")) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=list(columns))


# ----------------------------------------------------------------------------- registry
def test_registry_covers_every_raw_column(registry):
    assert {f.name for f in registry.fields.values() if f.kind == "raw"} == set(COLUMNS)


def test_masked_fields_have_the_agreed_availability(registry):
    assert {f.name: f.availability for f in registry.fields.values() if f.availability != "pre_event"} == {
        "newbalanceOrig": "post_event",
        "newbalanceDest": "post_event",
        "isFlaggedFraud": "reference_rule",
        "isFraud": "label",
    }


def test_every_field_has_a_source(registry):
    assert all(f.source.strip() for f in registry.fields.values())


def test_without_drain_leaves_out_everything_that_reveals_the_drain(registry):
    with_drain, without = (set(registry.feature_sets[k]) for k in ("with_drain", "without_drain"))
    assert with_drain - without == {"drains_account", "amount_to_oldbalance_org", "oldbalanceOrg"}
    assert without < with_drain
    # Any feature that uses the origin balance must be marked, so a new one cannot slip into without_drain.
    for f in registry.fields.values():
        if f.model_feature and ("oldbalanceOrg" in f.inputs or f.name == "oldbalanceOrg"):
            assert f.reveals_drain, f.name


def _edited(field: str, **changes) -> dict:
    raw = copy.deepcopy(RAW)
    next(f for f in raw["fields"] if f["name"] == field).update(changes)
    return raw


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (None, "must be a mapping"),
        (_edited("newbalanceOrig", model_feature=True), "post_event field cannot be a model feature"),
        (_edited("log_amount", inputs=["newbalanceOrig"]), "is post_event, not pre_event"),
        (_edited("log_amount", inputs=["isFraud"]), "is label, not pre_event"),
        (_edited("log_amount", inputs=["hour_of_day"]), "not a raw column"),
        (_edited("log_amount", inputs=[]), "must list its inputs"),
        (_edited("log_amount", name="made_up"), "no calculation"),
        (_edited("amount", availability="maybe"), "unknown availability"),
        (_edited("amount", source=" "), "non-empty text"),
        (_edited("amount", name="type"), "duplicate field"),
        (_edited("dest_prior_amount_24h", window={"start": -24, "end": 0}), "never the same step"),
        (_edited("dest_prior_amount_24h", window={"start": -1, "end": -24}), "after end"),
        (_edited("dest_prior_amount_24h", window="last day"), "window must be"),
        (_edited("dest_seen_before", window={"start": "first_step", "end": 0}), "never the same step"),
        (_edited("dest_seen_before", window={"start": "whenever", "end": -1}), "window must be"),
        ({**RAW, "feature_sets": {"x": ["isFraud"]}}, "masked"),
        ({**RAW, "feature_sets": {"without_drain": ["drains_account"]}}, "reveal the drain"),
    ],
)
def test_bad_registry_is_rejected(raw, message):
    with pytest.raises((RegistryError, FeatureAvailabilityError), match=message):
        builder.parse_registry(raw)


# ----------------------------------------------------------------------------- values
def test_event_features_by_hand():
    df = _frame(
        [
            (1, "TRANSFER", 100.0, 100.0, 5.0),  # empties the account
            (25, "CASH_OUT", 50.0, 0.0, 0.0),  # empty origin: divide by 1, not by 0
            (47, "PAYMENT", 0.0, 0.0, 0.0),  # zero amount is not a drain
            (48, "CASH_IN", 10.0, 40.0, 7.0),
        ],
        ("step", "type", "amount", "oldbalanceOrg", "oldbalanceDest"),
    )
    names = ["type", "amount", "log_amount", "oldbalanceDest", "amount_to_oldbalance_org", "hour_of_day"]
    X = builder.build_features(df, [*names, "drains_account"]).X
    assert X["drains_account"].tolist() == [1, 0, 0, 0]
    assert X["amount_to_oldbalance_org"].tolist() == [1.0, 50.0, 0.0, 0.25]
    assert X["hour_of_day"].tolist() == [1, 1, 23, 0]
    np.testing.assert_allclose(X["log_amount"], np.log([101.0, 51.0, 1.0, 11.0]))
    assert list(X["type"].cat.categories) == ["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]


def test_history_by_hand():
    df = _frame(
        [
            (30, "A", 5.0),  # sees steps 6-29: the rows at 6 and 29
            (5, "A", 1.0),  # 25 steps earlier: outside the window
            (6, "A", 2.0),  # 24 steps earlier: inside
            (29, "A", 4.0),  # sees steps 5-28: the rows at 5 and 6
            (30, "A", 8.0),  # same step as the first row: neither sees the other
            (29, "B", 16.0),  # another destination
            (31, "A", 32.0),  # sees 29, 30 and 30
        ]
    )
    X = builder.build_features(df, HISTORY).X
    assert X["dest_prior_txn_count_24h"].tolist() == [2, 0, 1, 2, 2, 0, 3]
    assert X["dest_prior_amount_24h"].tolist() == [6.0, 0.0, 1.0, 3.0, 6.0, 0.0, 17.0]
    assert X["dest_seen_before"].tolist() == [1, 0, 1, 1, 1, 0, 1]


def test_seen_before_looks_at_the_whole_past_but_not_at_the_same_step():
    df = _frame([(1, "A", 1.0), (700, "A", 1.0), (700, "B", 1.0), (700, "B", 1.0), (743, "B", 1.0), (2, "C", 1.0)])
    assert builder.build_features(df, ["dest_seen_before"]).X["dest_seen_before"].tolist() == [0, 1, 0, 0, 1, 0]
    # Only the 24-step features forget the transaction at step 1.
    assert builder.build_features(df, HISTORY).X["dest_prior_txn_count_24h"].tolist() == [0, 0, 0, 0, 0, 0]


def test_history_matches_brute_force():
    rng = np.random.default_rng(1)
    n = 600
    columns = {"step": rng.integers(1, 90, n), "nameDest": rng.choice(list("ABCDE"), n)}
    df = pd.DataFrame({**columns, "amount": rng.integers(0, 10**6, n) / 100})
    X = builder.build_features(df, HISTORY).X
    for i, r in df.iterrows():
        past = df[(df["nameDest"] == r["nameDest"]) & df["step"].between(r["step"] - 24, r["step"] - 1)]
        assert X.loc[i, HISTORY[0]] == len(past)
        assert X.loc[i, HISTORY[1]] == pytest.approx(past["amount"].sum(), abs=1e-6)
        assert X.loc[i, HISTORY[2]] == ((df["nameDest"] == r["nameDest"]) & (df["step"] < r["step"])).any()


def test_row_order_and_index_are_kept(fixture_df):
    shuffled = fixture_df.sample(frac=1, random_state=0)
    a = builder.build_features(fixture_df).X
    b = builder.build_features(shuffled).X
    assert b.index.equals(shuffled.index)
    pd.testing.assert_frame_equal(b.sort_index(), a)


def test_periods_see_history_from_before_the_boundary():
    df = _frame([(400, "A", 3.0), (401, "A", 4.0)])
    parts = builder.build_periods(df, HISTORY)
    assert parts["train"].X[HISTORY].to_numpy().tolist() == [[0, 0.0, 0]]
    assert parts["calibration"].X[HISTORY].to_numpy().tolist() == [[1, 3.0, 1]]


# ----------------------------------------------------------------------------- provenance, bad input, report
def test_every_feature_carries_its_source(fixture_df, registry):
    for name, columns in registry.feature_sets.items():
        m = builder.build_features(fixture_df, name, registry)
        assert tuple(m.X.columns) == columns == tuple(m.provenance)
        evidence = m.evidence(0)
        assert [e["feature"] for e in evidence] == list(columns)
        assert all(registry.fields[e["feature"]].source in e["source"] for e in evidence)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("amount", -1.0, "negative or infinite"),
        ("amount", np.inf, "negative or infinite"),
        ("amount", np.nan, "missing values"),
        ("amount", 1e18, "too large"),
        ("type", "REFUND", "unknown values"),
    ],
)
def test_bad_rows_are_rejected(fixture_df, column, value, message):
    df = fixture_df.head(20).copy()
    df.loc[3, column] = value
    with pytest.raises(ValueError, match=message):
        builder.build_features(df)


def test_missing_input_column_and_empty_frame_are_rejected(fixture_df):
    with pytest.raises(ValueError, match="missing columns"):
        builder.build_features(fixture_df.drop(columns="oldbalanceOrg"))
    with pytest.raises(ValueError, match="no rows"):
        builder.build_features(fixture_df.head(0))


def test_history_coverage_report():
    df = _frame(
        [(1, "A", 1.0, "TRANSFER", 0), (2, "A", 1.0, "CASH_OUT", 1), (2, "B", 1.0, "PAYMENT", 0)],
        ("step", "nameDest", "amount", "type", "isFraud"),
    )
    report = builder.history_coverage(df, builder.build_features(df, HISTORY).X)
    first = report[(report["feature"] == HISTORY[0]) & (report["period"] == "train")].iloc[0]
    assert first["all_types"] == pytest.approx(1 / 3)
    assert (first["transfer_cash_out"], first["legit"], first["fraud"]) == (0.5, 0.0, 1.0)


def test_cli_reports_missing_input(tmp_path, capsys):
    assert builder.main(["--input", str(tmp_path / "nope.parquet")]) == 1
    assert "make data" in capsys.readouterr().err
