"""Model versions, policies and the audit log."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from fraudlens.db.schema import AuditEntry, ModelVersion, Policy, User
from fraudlens.scoring import models, queue, score
from fraudlens.services.access import ANALYST, AUDITOR, INVESTIGATOR, SUPERVISOR, Context, service

MAX_ROWS = 1000


@dataclass(frozen=True)
class ModelSummary:
    id: int
    name: str
    version: str
    sha256: str
    is_demo: bool
    active: bool
    calibration: str | None
    training_steps: tuple[int, ...]
    created_at: datetime


@dataclass(frozen=True)
class PolicySummary:
    id: int
    version: int
    model_version_id: int
    model_name: str
    model_version: str
    is_demo: bool
    reviews_per_day: int
    note: str
    created_by: str
    created_at: datetime


@dataclass(frozen=True)
class AuditSummary:
    id: int
    at: datetime
    username: str | None
    action: str
    entity: str | None
    entity_id: int | None
    details: dict


@service(ANALYST, writes=True)
def register_model(ctx: Context, name: str, version: str = "latest") -> int:
    """Add a version from the model registry and score all saved transactions with it. Returns its ID."""
    model, is_new = models.register(ctx.session, name, version, ctx.app.registry_root, ctx.user.id)
    scored = score.score_saved_transactions(ctx.session, model)
    ctx.audit("register_model", "model_versions", model.row.id, new=is_new, scored=scored)
    return model.row.id


@service(ANALYST, SUPERVISOR, AUDITOR)
def list_models(ctx: Context) -> list[ModelSummary]:
    active = {row.id for row in models.active_versions(ctx.session)}
    return [
        ModelSummary(
            m.id, m.name, m.version, m.sha256, m.is_demo, m.id in active, m.calibration, tuple(m.training_steps),
            m.created_at,
        )
        for m in ctx.session.scalars(sa.select(ModelVersion).order_by(ModelVersion.id.desc()))
    ]  # fmt: skip


@service(SUPERVISOR, writes=True)
def set_policy(ctx: Context, model_version_id: int, reviews_per_day: int, note: str = "") -> int:
    """Add a policy version. It is active from the next import on, and orders the queue at once."""
    model = ctx.session.get(ModelVersion, model_version_id)
    if model is None:
        raise queue.PolicyError("unknown model version")
    policy = queue.add_policy(ctx.session, model, reviews_per_day, note.strip()[:500], ctx.user.id)
    ctx.audit("set_policy", "policies", policy.id, version=policy.version, reviews_per_day=reviews_per_day)
    return policy.id


@service(INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR)
def list_policies(ctx: Context) -> list[PolicySummary]:
    """Newest first; the first one is active."""
    query = (
        sa.select(Policy, ModelVersion, User.username)
        .join(ModelVersion, ModelVersion.id == Policy.model_version_id)
        .join(User, User.id == Policy.created_by)
        .order_by(Policy.version.desc())
    )
    return [
        PolicySummary(
            p.id, p.version, m.id, m.name, m.version, m.is_demo, p.reviews_per_day, p.note, name, p.created_at
        )
        for p, m, name in ctx.session.execute(query)
    ]


@service(SUPERVISOR, AUDITOR)
def list_audit_log(ctx: Context, limit: int = 200) -> list[AuditSummary]:
    """Newest first."""
    query = sa.select(AuditEntry, User.username).outerjoin(User).order_by(AuditEntry.id.desc())
    return [
        AuditSummary(e.id, e.at, name, e.action, e.entity, e.entity_id, e.details)
        for e, name in ctx.session.execute(query.limit(max(1, min(limit, MAX_ROWS))))
    ]
