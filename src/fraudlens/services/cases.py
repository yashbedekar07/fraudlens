"""Queue and case page. Everything shown was saved when the file was imported; nothing is calculated here."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session

from fraudlens.db.schema import (
    STATUSES,
    AuditEntry,
    Case,
    Decision,
    Explanation,
    KnownDestination,
    ModelVersion,
    Policy,
    Score,
    Transaction,
    User,
)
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
    calibration: str | None  # how the estimate was calibrated; None for rules
    raw_score: float
    simulated_risk_estimate: float | None  # None for rules: they give an order, not an estimate
    explanation_id: int
    base_value: float
    items: tuple[EvidenceItem, ...]  # largest contribution first


@dataclass(frozen=True)
class HistoryEntry:
    """One decision or correction, or the moment a case was taken or assigned."""

    at: datetime
    author: str
    action: str  # take_case, resume_case, assign_case, decide or correct_decision
    decision_id: int | None = None
    corrects_id: int | None = None
    from_status: str | None = None
    to_status: str | None = None
    reason_code: str | None = None
    note: str = ""
    model: str | None = None
    policy_version: int | None = None
    explanation_id: int | None = None
    assignee: str | None = None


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
    history: tuple[HistoryEntry, ...]  # oldest first


@dataclass(frozen=True)
class EarlierTransaction:
    step: int
    type: str
    amount: float


@dataclass(frozen=True)
class DestinationHistory:
    """What was known about the destination before this transaction. The same step never counts."""

    first_seen_step: int | None  # None: never seen in an earlier step
    total: int  # earlier transactions to it that are saved in this database
    latest: tuple[EarlierTransaction, ...]  # newest first


@dataclass(frozen=True)
class QueueRanks:
    by_model: dict[int, int]  # model version ID -> place, 1 is the first case to review
    total: int  # all cases in this database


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
    amounts: tuple[float | None, float | None] = (None, None),
    estimates: tuple[float | None, float | None] = (None, None),
    steps: tuple[int | None, int | None] = (None, None),
    opened_by: Collection[int] = (),
) -> QueuePage:
    """Cases in queue order: raw score of the active policy's model, then larger amount, then earlier row.

    The ranges include both ends; None means no limit. `estimates` filters by the simulated risk estimate of the
    active model. `opened_by` holds IDs of the model versions whose policy opened the case.
    """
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
    if opened_by:
        policies = sa.select(Policy.id).where(Policy.model_version_id.in_(opened_by))
        conditions.append(Case.policy_id.in_(policies))
    ranges = ((Transaction.amount, amounts), (Score.simulated_risk_estimate, estimates), (Transaction.step, steps))
    for column, (low, high) in ranges:
        if low is not None:
            conditions.append(column >= low)
        if high is not None:
            conditions.append(column <= high)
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


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def get_destination_history(ctx: Context, case_id: int, limit: int = 10) -> DestinationHistory:
    """Earlier transactions to the same destination, from strictly earlier steps only."""
    return destination_history(ctx, visible_case(ctx, case_id), limit)


def destination_history(ctx: Context, case: Case, limit: int = 10) -> DestinationHistory:
    t = ctx.session.get(Transaction, case.transaction_id)
    known = ctx.session.get(KnownDestination, t.dest_hash)
    earlier = (Transaction.dest_hash == t.dest_hash, Transaction.step < t.step)
    rows = ctx.session.execute(
        sa.select(Transaction.step, Transaction.type, Transaction.amount)
        .where(*earlier)
        .order_by(Transaction.step.desc(), Transaction.id.desc())
        .limit(max(1, min(limit, MAX_CASES)))
    )
    return DestinationHistory(
        first_seen_step=known.first_step if known and known.first_step < t.step else None,
        total=ctx.session.scalar(sa.select(sa.func.count(Transaction.id)).where(*earlier)),
        latest=tuple(EarlierTransaction(*row) for row in rows),
    )


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def get_queue_ranks(ctx: Context, case_id: int) -> QueueRanks:
    """Where this case would stand if each model ordered the queue. Same order as `queue_order`, all cases counted."""
    case = visible_case(ctx, case_id)
    t = ctx.session.get(Transaction, case.transaction_id)
    ranks = {}
    for score in ctx.session.scalars(sa.select(Score).where(Score.transaction_id == t.id)):
        first = (-score.raw_score, -t.amount, t.step, t.id)
        source, _ = queue_order(score.model_version_id)
        before = sa.tuple_(-Score.raw_score, -Transaction.amount, Transaction.step, Transaction.id) < sa.tuple_(*first)
        query = sa.select(sa.func.count(Case.id)).select_from(source)
        ranks[score.model_version_id] = ctx.session.scalar(query.where(before)) + 1
    return QueueRanks(ranks, ctx.session.scalar(sa.select(sa.func.count(Case.id))))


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
        history=_history(session, case.id),
    )


def _history(session: Session, case_id: int) -> tuple[HistoryEntry, ...]:
    """In the order of the audit log, which every change writes to."""
    decisions = {
        d.id: (d, f"{m.name} {m.version}", p.version)
        for d, m, p in session.execute(
            sa.select(Decision, ModelVersion, Policy)
            .join(ModelVersion, ModelVersion.id == Decision.model_version_id)
            .join(Policy, Policy.id == Decision.policy_id)
            .where(Decision.case_id == case_id)
        )
    }
    entries = session.execute(
        sa.select(AuditEntry, User.username)
        .join(User)
        .where(AuditEntry.entity == "cases", AuditEntry.entity_id == case_id)
        .order_by(AuditEntry.id)
    )
    out = []
    for entry, author in entries:
        if "decision_id" not in entry.details:
            assignee = entry.details.get("assignee", author)
            out.append(HistoryEntry(entry.at, author, entry.action, to_status="in_review", assignee=assignee))
            continue
        d, model, policy = decisions[entry.details["decision_id"]]
        out.append(
            HistoryEntry(
                d.created_at,
                author,
                entry.action,
                d.id,
                d.corrects_id,
                d.from_status,
                d.to_status,
                d.reason_code,
                d.note,
                model,
                policy,
                d.explanation_id,
            )
        )
    return tuple(out)


def _model_view(model: ModelVersion, score: Score, explanation: Explanation) -> ModelView:
    items = [EvidenceItem(name, value, part, model.feature_sources[name]) for name, value, part in explanation.items]
    return ModelView(
        model_version_id=model.id,
        name=model.name,
        version=model.version,
        is_demo=model.is_demo,
        calibration=model.calibration,
        raw_score=score.raw_score,
        simulated_risk_estimate=score.simulated_risk_estimate,
        explanation_id=explanation.id,
        base_value=explanation.base_value,
        items=tuple(sorted(items, key=lambda i: -abs(i.contribution))),
    )
