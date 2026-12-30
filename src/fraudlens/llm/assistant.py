"""Answer a question about one case (P3.7).

The language model gets the evidence of this case and four read-only tools. The tools look things up in an object
that was made before the model starts: there is no way from here to the database, to another case or to a decision.
Every answer is checked. If there is no model, no answer in time or a check fails, the fixed summary is used.
"""

from __future__ import annotations

import json
import logging
import time

from fraudlens import evidence
from fraudlens.features.builder import load_registry
from fraudlens.llm import guard
from fraudlens.llm.providers import Provider, ProviderError
from fraudlens.models.rules import RULES
from fraudlens.redaction import redact
from fraudlens.services.access import Actor, App
from fraudlens.services.assistant import (
    MAX_ANSWER,
    MAX_QUESTION,
    AssistantEvidence,
    Transcript,
    find_model_answer,
    get_assistant_evidence,
    save_answer,
)

log = logging.getLogger(__name__)

MAX_ROUNDS = 4  # tool rounds before the model has to answer
EXTRA_CITATIONS = ("history", "comparison")  # for the two tools that are not about one feature
SYSTEM = (
    "You help an investigator to read one case from a simulated system with synthetic data.\n"
    "Rules:\n"
    "1. Describe the transaction and the signals of the model, never a person. Never use the word fraud.\n"
    "2. Call the score a 'simulated risk estimate'. It only orders cases for review.\n"
    "3. Only use numbers that are in the evidence, written the same way. Do not calculate new ones.\n"
    "4. Only use information from the evidence or a tool. If it is missing, say that the case does not show it.\n"
    "5. After each statement put the feature it is based on in square brackets, for example [amount]. Use [history] "
    "for the account history and [comparison] for the comparison of models.\n"
    "6. Mention that the model can be wrong, and one innocent explanation.\n"
    "7. Do not say what to decide. The investigator decides.\n"
    "8. Answer in simple English, at most five sentences, without lists."
)
DECLINED = (
    "Sorry, I cannot judge a person or tell you what to decide. That decision is yours. This is what the saved "
    "evidence shows about the transaction."
)


def _tool(name: str, description: str, properties: dict | None = None) -> dict:
    parameters = {"type": "object", "properties": properties or {}, "required": list(properties or {})}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


TOOLS = [
    _tool("get_case_evidence", "The transaction, the simulated risk estimate and the signals of the model."),
    _tool("compare_models", "Estimate and strongest signals of every model for this case."),
    _tool("get_account_history", "Earlier transactions to the same recipient."),
    _tool(
        "explain_feature",
        "What a feature means, where it comes from and a common legitimate reason for it.",
        {"feature": {"type": "string", "description": "for example dest_seen_before"}},
    ),
]


def run_tool(found: AssistantEvidence, name: str, arguments: dict) -> object:
    if name not in found.tools:
        return {"error": "unknown tool"}
    if name == "explain_feature":
        return found.tools[name].get(str(arguments.get("feature")), {"error": "this feature is not part of the case"})
    return found.tools[name]


def template(found: AssistantEvidence, declined: bool = False) -> str:
    """The same evidence always gives the same text. It never depends on the question."""
    parts = [DECLINED] if declined else []
    parts.append(evidence.summary(found.model))
    reasons = evidence.innocent_reasons(found.model)
    if reasons:
        parts.append("Common legitimate reasons: " + " ".join(reasons))
    used = evidence.strongest(found.model, True) + evidence.strongest(found.model, False)
    if used:
        parts.append("Evidence used: " + " ".join(f"[{i.feature}]" for i in used))
    return "\n\n".join(parts)


def available(found: AssistantEvidence) -> set[str]:
    return {*found.tools["explain_feature"], *EXTRA_CITATIONS}


def known_features() -> set[str]:
    """Only names that cannot be a normal word: 'type', 'step' and 'amount' are also plain English."""
    names = {*load_registry().fields, *RULES}
    return {n for n in names if "_" in n or n != n.lower()}


def ask_model(provider: Provider, found: AssistantEvidence, question: str, timeout: float) -> str:
    """The checked answer of the model. Raises ProviderError with the reason if there is none."""
    end = time.monotonic() + timeout
    first = json.dumps(found.tools["get_case_evidence"])
    seen = [first]
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Evidence of this case:\n{first}\n\nQuestion of the investigator: {question}"},
    ]
    for number in range(MAX_ROUNDS + 1):
        left = end - time.monotonic()
        if left <= 0:
            raise ProviderError("timeout")
        reply = provider.chat(messages, TOOLS if number < MAX_ROUNDS else [], left)
        if not reply.calls:
            break
        messages.append(reply.message)
        for call in reply.calls:
            result = json.dumps(run_tool(found, call.name, call.arguments))
            seen.append(result)
            messages.append(provider.tool_message(call, result))
    else:
        raise ProviderError("error")
    answer = reply.text.strip()
    wrong = guard.problems(answer, "\n".join(seen), available(found), known_features())
    if len(answer) > MAX_ANSWER:
        wrong.append("length")
    if wrong:
        log.warning("blocked an answer about case %s: %s", found.case_id, ", ".join(wrong))
        raise ProviderError(f"blocked: {wrong[0]}")
    return answer


def ask(app: App, actor: Actor, case_id: int, question: str, provider: Provider | None, timeout: float) -> Transcript:
    """Answer and save. Works without any language model."""
    question = redact(" ".join(question.split()))[:MAX_QUESTION]
    if not question:
        raise ValueError("the question is empty")
    found = get_assistant_evidence(app, actor, case_id)
    if guard.asks_for_verdict(question):
        return save_answer(app, actor, case_id, found.sha256, question, template(found, True), fallback="declined")
    if provider is None:
        return save_answer(app, actor, case_id, found.sha256, question, template(found), fallback="off")
    try:
        answer = find_model_answer(app, actor, case_id, question, provider.name)
        if answer is None:
            answer = ask_model(provider, found, question, timeout)
    except ProviderError as error:
        return save_answer(
            app, actor, case_id, found.sha256, question, template(found), provider.name, fallback=error.reason
        )
    return save_answer(app, actor, case_id, found.sha256, question, answer, provider.name)
