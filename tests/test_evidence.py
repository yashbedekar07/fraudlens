"""Evidence texts (P3.6)."""

from __future__ import annotations

import pytest

from fraudlens import evidence
from fraudlens.features.builder import load_registry
from fraudlens.models.rules import RULES
from fraudlens.scoring.models import MODEL_NAMES
from fraudlens.services.cases import EvidenceItem, ModelView


def view(*items, name="lightgbm_without_drain", estimate=0.25) -> ModelView:
    evidence_items = tuple(EvidenceItem(f, v, c, "source") for f, v, c in items)
    return ModelView(1, name, "v1", False, None, 0.0, estimate, 1, 0.0, evidence_items)


def test_every_model_and_feature_has_a_label_and_a_comparison():
    registry = load_registry()
    used = {name for names in registry.feature_sets.values() for name in names} | set(RULES)
    assert used <= set(evidence.FEATURE_LABELS)
    assert set(MODEL_NAMES) == set(evidence.MODEL_LABELS)
    assert sorted(n for names in evidence.COMPARISONS.values() for n in names) == sorted(MODEL_NAMES)
    assert {evidence.SAME_REASON.get(name, name) for name in used} <= set(evidence.INNOCENT_REASONS)


def test_summary_names_the_strongest_signals_in_both_directions():
    text = evidence.summary(view(("type", "CASH_OUT", 5.0), ("dest_seen_before", 1, -2.0), ("amount", 1234.5, 0.4)))
    assert "25.00%" in text and "simulated risk estimate" in text
    assert "raised most by: transaction type (CASH_OUT), amount (1,234.50)" in text
    assert "lowered most by: recipient seen before (yes)" in text
    assert "not proof" in text


def test_a_rule_has_no_estimate_and_may_not_fire():
    text = evidence.summary(
        view(("large_amount", 0, 0.0), ("amount", 5.0, 0.0), name="rule_amount_only", estimate=None)
    )
    assert "not a risk estimate" in text and "No signal raised the score" in text and "%" not in text


def test_innocent_reasons_only_for_signals_that_raised_the_score():
    reasons = evidence.innocent_reasons(
        view(("amount", 9.0, 3.0), ("log_amount", 2.0, 2.0), ("hour_of_day", 3, 1.0), ("dest_seen_before", 1, -4.0))
    )
    assert reasons == [evidence.INNOCENT_REASONS["amount"], evidence.INNOCENT_REASONS["hour_of_day"]]
    assert evidence.innocent_reasons(view(("amount", 9.0, -3.0))) == []


@pytest.mark.parametrize("text", [*evidence.INNOCENT_REASONS.values()])
def test_texts_never_accuse(text):
    from llm_benchmark import accusations

    assert accusations(text) == []
