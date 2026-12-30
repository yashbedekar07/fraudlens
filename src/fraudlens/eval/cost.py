"""Expected cost of an operating point (P2.6, issue #14). Pure functions, so the app can reuse them.

    cost = missed fraud amount * share lost + false alerts * cost per false alert + alerts * cost per review

Every unit cost comes from configs/costs.yaml and is our own assumption, not a measured value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_COSTS = REPO_ROOT / "configs" / "costs.yaml"


class CostConfigError(ValueError):
    """The cost file is invalid."""


@dataclass(frozen=True)
class CostScenario:
    name: str
    missed_fraud_share: float  # share of a missed fraud amount that is lost
    false_alert: float  # per false alert, on top of the review
    review: float  # per alert

    def __post_init__(self) -> None:
        for field in ("missed_fraud_share", "false_alert", "review"):
            value = getattr(self, field)
            if not isinstance(value, int | float) or isinstance(value, bool) or not 0 <= value < float("inf"):
                raise CostConfigError(f"{self.name}: {field} must be a number of at least 0, got {value!r}")
        if self.missed_fraud_share > 1:
            raise CostConfigError(f"{self.name}: missed_fraud_share cannot be above 1")

    def cost(self, missed_amount, false_alerts, alerts):
        """Works for single numbers and for numpy arrays."""
        return self.missed_fraud_share * missed_amount + self.false_alert * false_alerts + self.review * alerts


def load_costs(path: Path = DEFAULT_COSTS) -> dict[str, CostScenario]:
    """One CostScenario per review-cost case. Every value must be marked as an assumption."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    try:
        entries = [raw["missed_fraud_share"], raw["false_alert"], *raw["review"].values()]
        if any(entry["assumption"] is not True for entry in entries):
            raise CostConfigError("every cost must be marked `assumption: true`")
        return {
            name: CostScenario(name, raw["missed_fraud_share"]["value"], raw["false_alert"]["value"], entry["value"])
            for name, entry in raw["review"].items()
        }
    except (KeyError, TypeError, AttributeError) as e:
        raise CostConfigError(f"costs file is incomplete: {e!r}") from e
