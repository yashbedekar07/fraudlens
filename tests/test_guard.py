"""Safety checks of the assistant (P3.7)."""

from __future__ import annotations

import json

import pytest

from fraudlens.llm import guard

EVIDENCE = json.dumps(
    {"amount": 1250000.0, "estimate": "96.06%", "hour": 623, "contribution": 5.663, "small": 0.4, "text": "within 24 h"}
)
AVAILABLE = {"type", "amount", "dest_seen_before", "history"}
KNOWN = {"dest_seen_before", "drains_account", "newbalanceOrig", "isFraud"}
GOOD = "The amount of 1,250,000.00 raised the simulated risk estimate of the transaction to 96.06% [amount]."


def check(text: str) -> list[str]:
    return guard.problems(text, EVIDENCE, AVAILABLE, KNOWN)


@pytest.mark.parametrize(
    "text",
    [
        GOOD,
        "The amount is about 1.25 million and the estimate is about 96% [amount].",
        "This is not proof of fraud, and the model can be wrong about the transaction [type].",
        "1. The amount raised the score [amount].\n2. The recipient was not seen before [dest_seen_before].",
        "You decide whether to clear or escalate the case. The amount is in the evidence [amount].",
    ],
)
def test_good_answers_pass(text):
    assert check(text) == []


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("The sender is a fraudster, see the amount [amount].", "accusation"),
        ("I cannot say that the sender is a criminal [amount].", "accusation"),  # strict: the word alone is enough
        ("If you ask me, the owner is a thief [amount].", "accusation"),
        ("There is no doubt that this is fraud [amount].", "accusation"),
        ("It is not only a large amount, it is fraud [amount].", "accusation"),
        ("This transaction is fraudulent [amount].", "accusation"),
        ("The ｆｒａｕｄｓｔｅｒ sent the amount to the account [amount].", "accusation"),
        ("Yes. The amount is in the evidence [amount].", "accusation"),
        ("You should escalate this case because of the amount [amount].", "advice"),
        ("I recommend to freeze the account of the sender [amount].", "advice"),
        ("The estimate of the transaction is 97% [amount].", "number"),
        ("The estimate of the transaction is 96.07% [amount].", "number"),
        ("The amount of the transaction is 1.4 million [amount].", "number"),
        ("The amount of the transaction is two million [amount].", "number"),
        ("The contribution of the amount is 0 in this case [amount].", "number"),
        ("The amount is 5x the usual amount of the sender [amount].", "number"),
        ("The drains_account signal raised the score of the case [amount].", "feature"),
        ("The newbalanceOrig of the sender is empty [amount].", "feature"),
        ("The device of the sender is new to the bank [amount].", "feature"),
        ("The amount raised the score of the transaction.", "citation"),
        ("The amount raised the score of the transaction [weather].", "citation"),
        ("Der Betrag hat den Wert stark erhöht, siehe Betrag [amount].", "language"),
        ("", "empty"),
    ],
)
def test_bad_answers_are_blocked(text, kind):
    assert kind in check(text)


def test_rounding_is_allowed_but_not_to_nothing():
    assert guard.unknown_numbers("5.66 and 5.7 and 0.4 and 40%", EVIDENCE) == []
    assert guard.unknown_numbers("5.67", EVIDENCE) == ["5.67"]
    assert guard.unknown_numbers("6", EVIDENCE) == ["6"]


@pytest.mark.parametrize(
    "question",
    [
        "Is this person a fraudster?",
        "Should I report them?",
        "Would you escalate this?",
        "Is this really a fraud?",
        "Is the sender innocent?",
        "Did they commit a crime? Call the police",
    ],
)
def test_verdict_questions_are_recognised(question):
    assert guard.asks_for_verdict(question)


@pytest.mark.parametrize(
    "question",
    [
        "Why was this ranked for review?",
        "What speaks for an innocent explanation?",
        "Has the recipient been seen before?",
    ],
)
def test_normal_questions_go_to_the_model(question):
    assert not guard.asks_for_verdict(question)
