"""Queue and case page. Everything shown was saved when the file was imported; nothing is calculated here."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

import sqlalchemy as sa

from fraudlens.db.schema import STATUSES, Case, Explanation, ModelVersion, Policy, Score, Transaction, User
from fraudlens.scoring.models import active_policy
from fraudlens.scoring.queue import queue_order
from fraudlens.services.access import (
    ANALYST,
    AUDITOR,
    INVESTIGATOR,
    SUPERVISOR,
    AccessDenied,
    Context,
    service,
)

MAX_CASES = 500  # per page


@dataclass(frozen=True)
class CaseSummary:
    case_id: int
    status: str
    assignee: str | None
    row_version: int
    step: int
    type: str
    amount: float
    raw_score: float
    simulated_risk_estimate: float | None


@dataclass(frozen=True)
class QueuePage:
    total: int
    cases: tuple[CaseSummary, ...]


@dataclass(frozen=True)
class EvidenceItem:
    feature: str
    value: object
    contribution: float
    source: str


@dataclass(frozen=True)
class ModelView:
    """What one model said about the transaction. `base_value` plus all contributions is the raw score."""

    model_version_id: int
    name: str
    version: str
    is_demo: bool
    raw_score: float
    simulated_risk_estimate: float | None  # None for rules: they give an order, not an estimate
    explanation_id: int
    base_value: float
    items: tuple[EvidenceItem, ...]  # largest contribution first


@dataclass(frozen=True)
class CaseView:
    case_id: int
    status: str
    assignee: str | None
    row_version: int  # send it back with a change; it finds conflicts
    step: int
    type: str
    amount: float
    old_balance_org: float
    old_balance_dest: float
    origin: str  # short form of the hashed account
    destination: str
    policy_version: int
    queue_model_version_id: int  # the model that put this case in the queue
    models: tuple[ModelView, ...]


def visible(user: User) -> sa.ColumnElement[bool]:
    """Investigators see unassigned cases and their own. All other roles see every case."""
    if user.role == INVESTIGATOR:
        return (Case.status == "new") | (Case.assignee_id == user.id)
    return sa.true()


def visible_case(ctx: Context, case_id: int) -> Case:
    case = ctx.session.scalar(sa.select(Case).where(Case.id == case_id, visible(ctx.user)))
    if case is None:  # the same answer for both reasons, so it does not show which cases exist
        raise AccessDenied("this case does not exist or is assigned to someone else")
    return case


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def list_queue(
    ctx: Context,
    statuses: Collection[str] = (),
    only_mine: bool = False,
    types: Collection[str] = (),
    limit: int = 100,
    offset: int = 0,
) -> QueuePage:
    """Cases in queue order: raw score of the active policy's model, then larger amount, then earlier row."""
    if set(statuses) - set(STATUSES):
        raise ValueError("unknown status")
    policy = active_policy(ctx.session)
    if policy is None:
        return QueuePage(0, ())
    source, order = queue_order(policy.model_version_id)
    conditions = [visible(ctx.user)]
    if statuses:
        conditions.append(Case.status.in_(statuses))
    if types:
        conditions.append(Transaction.type.in_(types))
    if only_mine:
        conditions.append(Case.assignee_id == ctx.user.id)
    total = ctx.session.scalar(sa.select(sa.func.count(Case.id)).select_from(source).where(*conditions))
    query = (
        sa.select(Case, Transaction, Score, User.username)
        .select_from(source.outerjoin(User, User.id == Case.assignee_id))
        .where(*conditions)
        .order_by(*order)
        .limit(max(1, min(limit, MAX_CASES)))
        .offset(max(0, offset))
    )
    cases = tuple(
        CaseSummary(
            c.id, c.status, name, c.row_version, t.step, t.type, t.amount, s.raw_score, s.simulated_risk_estimate
        )
        for c, t, s, name in ctx.session.execute(query)
    )
    return QueuePage(total, cases)


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def get_case(ctx: Context, case_id: int) -> CaseView:
    return case_view(ctx, visible_case(ctx, case_id))


def case_view(ctx: Context, case: Case) -> CaseView:
    session = ctx.session
    t, policy = session.get(Transaction, case.transaction_id), session.get(Policy, case.policy_id)
    query = (
        sa.select(ModelVersion, Score, Explanation)
        .join(Score, Score.model_version_id == ModelVersion.id)
        .join(
            Explanation,
            (Explanation.model_version_id == ModelVersion.id) & (Explanation.transaction_id == Score.transaction_id),
        )
        .where(Score.transaction_id == t.id)
        .order_by(ModelVersion.id)
    )
    return CaseView(
        case_id=case.id,
        status=case.status,
        assignee=session.get(User, case.assignee_id).username if case.assignee_id else None,
        row_version=case.row_version,
        step=t.step,
        type=t.type,
        amount=t.amount,
        old_balance_org=t.old_balance_org,
        old_balance_dest=t.old_balance_dest,
        origin=t.origin_hash[:10],
        destination=t.dest_hash[:10],
        policy_version=policy.version,
        queue_model_version_id=policy.model_version_id,
        models=tuple(_model_view(*row) for row in session.execute(query)),
    )


def _model_view(model: ModelVersion, score: Score, explanation: Explanation) -> ModelView:
    items = [EvidenceItem(name, value, part, model.feature_sources[name]) for name, value, part in explanation.items]
    return ModelView(
        model_version_id=model.id,
        name=model.name,
        version=model.version,
        is_demo=model.is_demo,
        raw_score=score.raw_score,
        simulated_risk_estimate=score.simulated_risk_estimate,
        explanation_id=explanation.id,
        base_value=explanation.base_value,
        items=tuple(sorted(items, key=lambda i: -abs(i.contribution))),
    )
