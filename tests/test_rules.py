"""Rule baseline (P2.1): rules, ranking, tie-break and tuning on train only. Synthetic data only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fraudlens.data.split import SplitConfigError, load_config, require_period
from fraudlens.eval.ranking import rank_order
from fraudlens.features import builder
from fraudlens.models.rules import RULES, RuleBaseline, reference_rule_score, tune_threshold


def _frame(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["type", "amount", "oldbalanceOrg"])


CASES = _frame(
    [
        ("TRANSFER", 500.0, 500.0),  # both rules
        ("CASH_OUT", 500.0, 9000.0),  # large amount only
        ("CASH_OUT", 99.0, 100.0),  # exactly 99% of the balance
        ("CASH_OUT", 98.9, 100.0),  # just below 99%
        ("TRANSFER", 200.0, 9000.0),  # exactly T is not above T
        ("PAYMENT", 500.0, 500.0),  # wrong type: never fires
        ("TRANSFER", 700.0, 700.0),  # both rules, larger amount
    ]
)


def test_rules_and_explanations_by_hand():
    assert RuleBaseline(200.0).explain(CASES) == [
        ["large_amount", "takes_whole_balance"],
        ["large_amount"],
        ["takes_whole_balance"],
        [],
        [],
        [],
        ["large_amount", "takes_whole_balance"],
    ]


def test_score_ranks_by_rules_fired_then_amount():
    score = RuleBaseline(200.0).score(CASES)
    assert rank_order(score, CASES["amount"].to_numpy())[:4].tolist() == [6, 0, 1, 2]
    assert (score[[3, 4, 5]] == 0).all()
    assert ((score > 0) == [bool(names) for names in RuleBaseline(200.0).explain(CASES)]).all()


def test_two_rules_always_beat_one_even_for_huge_amounts():
    df = _frame([("TRANSFER", 1e9, 1e12), ("TRANSFER", 201.0, 201.0)])
    score = RuleBaseline(200.0).score(df)
    assert score[1] > score[0]


@pytest.mark.parametrize(
    ("amount", "balance", "fires"),
    [
        (500.0, 0.0, False),  # zero balance: there is nothing to empty
        (0.0, 0.0, False),
        (100.0, 100.0, True),  # amount equal to the balance
        (99.0, 100.0, True),  # lower edge
        (98.9, 100.0, False),
        (100.9, 100.0, True),  # slightly above, inside 1%
        (101.1, 100.0, False),  # above the balance by more than 1%
        (5000.0, 100.0, False),  # far above the balance
    ],
)
@pytest.mark.parametrize("kind", ["TRANSFER", "CASH_OUT"])
def test_balance_rule_needs_about_the_whole_balance(kind, amount, balance, fires):
    df = _frame([(kind, amount, balance)])
    assert RuleBaseline(1e6).explain(df) == [["takes_whole_balance"] if fires else []]
    assert (RuleBaseline(1e6).score(df)[0] > 0) == fires


def test_version_without_the_balance_rule_uses_only_type_and_amount():
    rule = RuleBaseline(200.0, use_balance=False)
    assert rule.explain(CASES) == [["large_amount"], ["large_amount"], [], [], [], [], ["large_amount"]]
    # The origin balance must have no influence at all.
    np.testing.assert_array_equal(rule.score(CASES), rule.score(CASES.drop(columns="oldbalanceOrg")))


def test_tie_break_is_amount_then_row_order():
    assert rank_order(np.array([1.0, 1, 2, 1]), np.array([5.0, 9, 1, 5])).tolist() == [2, 1, 0, 3]


def test_ranking_rejects_bad_input():
    with pytest.raises(ValueError, match="finite"):
        rank_order(np.array([np.nan]), np.array([1.0]))
    with pytest.raises(ValueError, match="equally long"):
        rank_order(np.array([1.0]), np.array([1.0, 2.0]))


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_threshold_must_be_positive(bad):
    with pytest.raises(ValueError, match="positive"):
        RuleBaseline(bad)


def _train_rows() -> pd.DataFrame:
    df = _frame([("TRANSFER", a, 1e9) for a in (100.0, 200.0, 300.0, 400.0)] + [("TRANSFER", 50.0, 10.0)] * 4)
    return df.assign(step=[1, 100, 200, 400, 5, 6, 7, 8], isFraud=[0, 0, 1, 1, 0, 0, 0, 0])


def test_tuning_picks_the_best_threshold():
    rule, table = tune_threshold(_train_rows(), load_config(), candidates=[1000, 250])
    assert rule.amount_threshold == 250
    assert table["pr_auc"].max() == table.set_index("amount_threshold")["pr_auc"][250.0]


@pytest.mark.parametrize("step", [401, 501, 601])
def test_tuning_refuses_rows_after_train(step):
    df = _train_rows()
    df.loc[0, "step"] = step
    with pytest.raises(SplitConfigError, match="outside the train period"):
        tune_threshold(df, load_config())


def test_require_period_errors():
    with pytest.raises(SplitConfigError, match="unknown period"):
        require_period(pd.Series([1]), load_config(), "holiday")
    with pytest.raises(SplitConfigError, match="no rows"):
        require_period(pd.Series([], dtype=int), load_config(), "train")


def test_reference_rule_is_reported_but_never_a_feature():
    assert reference_rule_score(pd.DataFrame({"isFlaggedFraud": [0, 1]})).tolist() == [0.0, 1.0]
    with pytest.raises(builder.FeatureAvailabilityError, match="masked"):
        builder.load_registry().require_model_features(["isFlaggedFraud"])
    assert set(RULES) == {"large_amount", "takes_whole_balance"}
