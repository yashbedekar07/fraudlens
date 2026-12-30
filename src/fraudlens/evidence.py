"""Fixed texts that explain a model's signals: labels, a short summary and innocent explanations (P3.6).

No AI model writes any of this. The assistant falls back to `summary` when its model is off or its answer is blocked.
"""

from __future__ import annotations

from fraudlens.services.cases import EvidenceItem, ModelView

MODEL_LABELS = {
    "rule_baseline": "Rule: whole balance",
    "rule_amount_only": "Rule: amount only",
    "logistic_with_drain": "Logistic regression, with balance signal",
    "logistic_without_drain": "Logistic regression",
    "lightgbm_with_drain": "LightGBM, with balance signal",
    "lightgbm_without_drain": "LightGBM",
}
# The three models side by side, for each feature set. A rule is only compared with models that see the same signals.
COMPARISONS = {
    "without_drain": ("rule_amount_only", "logistic_without_drain", "lightgbm_without_drain"),
    "with_drain": ("rule_baseline", "logistic_with_drain", "lightgbm_with_drain"),
}
COMPARISON_LABELS = {"without_drain": "Without balance signal", "with_drain": "With balance signal"}

FEATURE_LABELS = {
    "type": "Transaction type",
    "amount": "Amount",
    "log_amount": "Amount (log scale)",
    "oldbalanceOrg": "Sender balance before",
    "oldbalanceDest": "Recipient balance before",
    "amount_to_oldbalance_org": "Amount divided by sender balance",
    "hour_of_day": "Hour of the day",
    "drains_account": "Takes the whole balance",
    "dest_seen_before": "Recipient seen before",
    "large_amount": "Amount above the rule's limit",
    "takes_whole_balance": "Takes about the whole balance",
}
YES_NO = {"drains_account", "dest_seen_before", "large_amount", "takes_whole_balance"}
# Common legitimate reasons for a signal that raised the score. General knowledge, not a finding about this case.
INNOCENT_REASONS = {
    "type": "Transfers and cash withdrawals are everyday transactions. Almost all of them are legitimate.",
    "amount": "Rent, a car, a house deposit or a business invoice can explain a large amount.",
    "oldbalanceOrg": "A high or low balance is normal for many customers, for example just after a salary payment.",
    "oldbalanceDest": "An empty recipient account can simply be new, or used only to pass on money within a family.",
    "balance": "People empty an account when they close it, change banks or move savings.",
    "hour_of_day": "Shift workers, travellers and scheduled payments create transactions at unusual hours.",
    "dest_seen_before": "Everyone pays a new recipient for the first time at some point.",
}
SAME_REASON = {
    "log_amount": "amount",
    "large_amount": "amount",
    "drains_account": "balance",
    "takes_whole_balance": "balance",
    "amount_to_oldbalance_org": "balance",
}
SHOWN_SIGNALS = 3
CALIBRATION_LABELS = {"platt": "Platt scaling", "isotonic": "isotonic regression"}


def model_label(name: str) -> str:
    return MODEL_LABELS.get(name, name)


def calibration_label(method: str | None) -> str:
    return "none (rule)" if method is None else CALIBRATION_LABELS.get(method, method)


def feature_label(name: str) -> str:
    return FEATURE_LABELS.get(name, name)


def value_text(item: EvidenceItem) -> str:
    if item.feature in YES_NO:
        return "yes" if item.value else "no"
    return f"{item.value:,.2f}" if isinstance(item.value, float) else str(item.value)


def strongest(model: ModelView, raises: bool, limit: int = SHOWN_SIGNALS) -> list[EvidenceItem]:
    """Signals that raised (or lowered) the score, strongest first. Tiny contributions are left out."""
    sign = 1 if raises else -1
    return [i for i in model.items if sign * i.contribution >= 0.0005][:limit]


def _listed(items: list[EvidenceItem]) -> str:
    return ", ".join(f"{feature_label(i.feature).lower()} ({value_text(i)})" for i in items)


def summary(model: ModelView) -> str:
    """The same evidence always gives the same text."""
    label = model_label(model.name)
    if model.simulated_risk_estimate is None:
        start = f"{label} gives an order for review, not a risk estimate."
    else:
        start = f"{label} gave this transaction a simulated risk estimate of {model.simulated_risk_estimate:.2%}."
    up, down = strongest(model, True), strongest(model, False)
    parts = [start]
    parts.append(f"The score was raised most by: {_listed(up)}." if up else "No signal raised the score.")
    if down:
        parts.append(f"It was lowered most by: {_listed(down)}.")
    parts.append("This only orders transactions for review. It is not proof, and there can be an innocent explanation.")
    return " ".join(parts)


def innocent_reasons(model: ModelView) -> list[str]:
    """Legitimate explanations for the strongest signals that raised the score, without repeats."""
    keys = dict.fromkeys(SAME_REASON.get(i.feature, i.feature) for i in strongest(model, True, limit=len(model.items)))
    return [INNOCENT_REASONS[key] for key in keys if key in INNOCENT_REASONS][:SHOWN_SIGNALS]
