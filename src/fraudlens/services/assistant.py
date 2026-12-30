"""What the assistant may read and what it leaves behind (P3.7). The model itself is called in `llm/assistant.py`,

outside of any database transaction, so a slow model never blocks the decisions of other users.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from fraudlens import evidence
from fraudlens.db.schema import AssistantTranscript, User
from fraudlens.services.access import ANALYST, AUDITOR, INVESTIGATOR, SUPERVISOR, Context, service
from fraudlens.services.cases import (
    CaseView,
    DestinationHistory,
    ModelView,
    case_view,
    destination_history,
    visible_case,
)

MAX_QUESTION = 500
MAX_ANSWER = 4000


class EvidenceChanged(RuntimeError):
    """The evidence is not the one of this case."""


@dataclass(frozen=True)
class AssistantEvidence:
    """Everything the assistant can see about one case, made once per question. `tools` maps tool name -> result."""

    case_id: int
    model: ModelView  # the model that ranked the case
    tools: dict
    sha256: str


@dataclass(frozen=True)
class Transcript:
    transcript_id: int
    author: str
    question: str
    answer: str
    source: str  # model or template
    llm: str | None
    fallback: str | None  # why the fixed text was used
    evidence_sha256: str
    created_at: datetime


def _estimate(model: ModelView) -> str:
    return (
        "none, a rule only gives an order"
        if model.simulated_risk_estimate is None
        else (f"{model.simulated_risk_estimate:.2%}")
    )


def _value(value: object) -> object:
    return round(value, 2) if isinstance(value, float) else value


def build_evidence(case: CaseView, history: DestinationHistory) -> AssistantEvidence:
    """No account, not even a pseudonym, no user name and no note is in here."""
    model = next(m for m in case.models if m.model_version_id == case.queue_model_version_id)
    tools = {
        "get_case_evidence": {
            "case_id": case.case_id,
            "transaction": {
                "type": case.type,
                "amount": _value(case.amount),
                "sender balance before": _value(case.old_balance_org),
                "recipient balance before": _value(case.old_balance_dest),
                "hour of the simulation": case.step,
            },
            "model": evidence.model_label(model.name),
            "simulated risk estimate": _estimate(model),
            "signals": [
                {
                    "feature": i.feature,
                    "meaning": evidence.feature_label(i.feature),
                    "value": evidence.value_text(i),
                    "contribution": round(i.contribution, 3),
                    "effect": "raises the score" if i.contribution > 0 else "lowers the score",
                }
                for i in model.items
                if round(i.contribution, 3)
            ],
        },
        "compare_models": [
            {
                "model": evidence.model_label(m.name),
                "simulated risk estimate": _estimate(m),
                "raised most by": [i.feature for i in evidence.strongest(m, True)],
                "lowered most by": [i.feature for i in evidence.strongest(m, False)],
            }
            for m in case.models
        ],
        "get_account_history": {
            "recipient seen in an earlier step": history.first_seen_step is not None,
            "first seen in hour": history.first_seen_step,
            "earlier transactions saved in this app": history.total,
            "latest": [{"hour": t.step, "type": t.type, "amount": _value(t.amount)} for t in history.latest],
        },
        "explain_feature": {
            i.feature: {
                "meaning": evidence.feature_label(i.feature),
                "comes from": i.source,
                "common legitimate reason": evidence.INNOCENT_REASONS.get(
                    evidence.SAME_REASON.get(i.feature, i.feature), ""
                ),
            }
            for m in case.models
            for i in m.items
        },
    }
    text = json.dumps([model.name, model.version, tools], sort_keys=True)
    return AssistantEvidence(case.case_id, model, tools, hashlib.sha256(text.encode()).hexdigest())


def _evidence(ctx: Context, case_id: int) -> AssistantEvidence:
    case = visible_case(ctx, case_id)
    return build_evidence(case_view(ctx, case), destination_history(ctx, case))


def _transcripts(ctx: Context, *conditions: sa.ColumnElement[bool]) -> list[Transcript]:
    t = AssistantTranscript
    rows = ctx.session.execute(sa.select(t, User.username).join(User).where(*conditions).order_by(t.id))
    return [
        Transcript(r.id, name, r.question, r.answer, r.source, r.llm, r.fallback, r.evidence_sha256, r.created_at)
        for r, name in rows
    ]


@service(INVESTIGATOR, SUPERVISOR)
def get_assistant_evidence(ctx: Context, case_id: int) -> AssistantEvidence:
    return _evidence(ctx, case_id)


@service(INVESTIGATOR, SUPERVISOR)
def find_model_answer(ctx: Context, case_id: int, question: str, llm: str) -> str | None:
    """An earlier answer of the same language model to the same question about the same evidence."""
    t = AssistantTranscript
    current = _evidence(ctx, case_id)
    return ctx.session.scalar(
        sa.select(t.answer)
        .where(
            t.case_id == case_id,
            t.model_version_id == current.model.model_version_id,
            t.evidence_sha256 == current.sha256,
            t.source == "model",
            t.llm == llm,
            sa.func.lower(t.question) == question.lower(),
        )
        .order_by(t.id.desc())
        .limit(1)
    )


@service(INVESTIGATOR, SUPERVISOR, writes=True)
def save_answer(
    ctx: Context,
    case_id: int,
    evidence_sha256: str,
    question: str,
    answer: str,
    llm: str | None = None,
    fallback: str | None = None,
) -> Transcript:
    """Save what the user is about to see. A text without `fallback` was written by the language model `llm`."""
    current = _evidence(ctx, case_id)
    if current.sha256 != evidence_sha256:
        raise EvidenceChanged("the evidence does not belong to this case")
    if not question.strip() or len(question) > MAX_QUESTION or not answer.strip() or len(answer) > MAX_ANSWER:
        raise ValueError("question or answer is empty or too long")
    if (llm is None) and (fallback is None):
        raise ValueError("either a language model or a reason for the fixed text is needed")
    row = AssistantTranscript(
        case_id=case_id,
        user_id=ctx.user.id,
        model_version_id=current.model.model_version_id,
        evidence_sha256=evidence_sha256,
        source="template" if fallback else "model",
        question=question,
        answer=answer,
        llm=llm,
        fallback=fallback,
    )
    ctx.session.add(row)
    ctx.session.flush()
    ctx.audit("assistant_answer", "assistant_transcripts", row.id, source=row.source, fallback=fallback)
    return _transcripts(ctx, AssistantTranscript.id == row.id)[0]


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def list_transcripts(ctx: Context, case_id: int) -> list[Transcript]:
    """Oldest first."""
    return _transcripts(ctx, AssistantTranscript.case_id == visible_case(ctx, case_id).id)
