"""Rule baseline (P2.1, issue #9): what a team without machine learning could deploy.

A transaction is flagged if its type is TRANSFER or CASH_OUT AND at least one rule fires:

    large_amount         amount > T
    takes_whole_balance  amount >= 0.99 * oldbalanceOrg

T is tuned on the train period only. PaySim's own `isFlaggedFraud` is available as a second reference rule for
reports. It is masked in the feature registry and never reaches a model.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from fraudlens.data.split import LABEL, SplitConfig, require_period

RISKY_TYPES = ("TRANSFER", "CASH_OUT")
BALANCE_SHARE = 0.99
RULES = {
    "large_amount": "amount is above the threshold",
    "takes_whole_balance": "amount is at least 99% of the origin balance",
}
THRESHOLD_CANDIDATES = (
    50_000, 100_000, 200_000, 300_000, 400_000, 500_000, 750_000,
    1_000_000, 2_000_000, 3_000_000, 5_000_000, 7_500_000, 10_000_000, 15_000_000, 20_000_000, 50_000_000,
)  # fmt: skip


@dataclass(frozen=True)
class RuleBaseline:
    amount_threshold: float

    def __post_init__(self) -> None:
        if not (np.isfinite(self.amount_threshold) and self.amount_threshold > 0):
            raise ValueError(f"amount_threshold must be a positive number, got {self.amount_threshold!r}")

    def fired(self, df: pd.DataFrame) -> pd.DataFrame:
        """One True/False column per rule. Other transaction types never fire a rule."""
        risky = df["type"].isin(RISKY_TYPES).to_numpy()
        amount, balance = df["amount"].to_numpy(), df["oldbalanceOrg"].to_numpy()
        return pd.DataFrame(
            {
                "large_amount": risky & (amount > self.amount_threshold),
                "takes_whole_balance": risky & (amount >= BALANCE_SHARE * balance),
            },
            index=df.index,
        )

    def score(self, df: pd.DataFrame) -> np.ndarray:
        """Number of rules fired (0, 1 or 2) plus a part below 1 that grows with the amount.

        So two rules always rank above one, and inside each group the larger amount comes first. Rows where no
        rule fires get exactly 0 and are not alerts. Equal scores are ordered by `eval.ranking.rank_order`.
        """
        count = self.fired(df).sum(axis=1).to_numpy()
        amount = df["amount"].to_numpy()
        return np.where(count > 0, count + amount / (amount + self.amount_threshold), 0.0)

    def explain(self, df: pd.DataFrame) -> list[list[str]]:
        """Names of the rules that fired for each row (keys of RULES); empty if none did."""
        fired = self.fired(df)
        return [[name for name, hit in zip(RULES, row, strict=True) if hit] for row in fired[list(RULES)].to_numpy()]


def reference_rule_score(df: pd.DataFrame) -> np.ndarray:
    """PaySim's own rule, 1 = flagged. For comparison in reports only, never a feature."""
    return df["isFlaggedFraud"].to_numpy().astype(float)


def tune_threshold(
    train: pd.DataFrame, split: SplitConfig, candidates: Sequence[float] = THRESHOLD_CANDIDATES
) -> tuple[RuleBaseline, pd.DataFrame]:
    """Pick the T whose score ranks the train rows best (average precision). Lowest T wins a tie.

    Raises SplitConfigError if any row is outside the train period.
    """
    require_period(train[split.split_column], split, "train")
    y = train[LABEL].to_numpy()
    rows = []
    for t in sorted(candidates):
        rule = RuleBaseline(float(t))
        rows.append({"amount_threshold": float(t), "pr_auc": average_precision_score(y, rule.score(train))})
    table = pd.DataFrame(rows)
    return RuleBaseline(float(table.loc[table["pr_auc"].idxmax(), "amount_threshold"])), table
