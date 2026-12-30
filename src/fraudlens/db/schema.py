"""Tables of the app (P3.1). SQLite now, portable to PostgreSQL.

Everything that explains a past decision is append-only: once written, a row can never be updated or deleted. The
migration enforces this with triggers, so it also holds for raw SQL. Only `users`, `cases`, `known_destinations`
and `app_state` can change.

No table has a column for `isFraud`, `isFlaggedFraud`, `newbalanceOrig` or `newbalanceDest`: the app must not know
them. Account IDs are stored as keyed hashes only.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("investigator", "supervisor", "analyst", "auditor")
STATUSES = ("new", "in_review", "cleared", "escalated", "confirmed_suspicious", "returned")
TYPES = ("CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER")
APPEND_ONLY = (
    "decisions",
    "audit_log",
    "import_batches",
    "transactions",
    "features",
    "model_versions",
    "scores",
    "explanations",
    "policies",
    "assistant_transcripts",
)
HASH_LENGTH = 32  # 128 bits of HMAC-SHA256, as hex


class UTCDateTime(sa.types.TypeDecorator):
    """Always UTC. SQLite forgets time zones, so they are added again when reading."""

    impl = sa.DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("a time without a time zone cannot be stored")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def utc_now() -> datetime:
    return datetime.now(UTC)


def one_of(column: str, values: tuple[str, ...]) -> sa.CheckConstraint:
    listed = ", ".join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f"{column} IN ({listed})", name=f"{column}_known")


class Base(DeclarativeBase):
    metadata = sa.MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", ROLES),)
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(sa.String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(sa.String(200))
    role: Mapped[str] = mapped_column(sa.String(20))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(sa.String(200))
    file_sha256: Mapped[str] = mapped_column(sa.String(64))
    row_count: Mapped[int]
    first_step: Mapped[int]
    last_step: Mapped[int]
    dropped_columns: Mapped[list] = mapped_column(sa.JSON)
    imported_by: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        sa.UniqueConstraint("batch_id", "row_number"),
        one_of("type", TYPES),
        sa.CheckConstraint("amount >= 0", name="amount_not_negative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(sa.ForeignKey("import_batches.id"))
    row_number: Mapped[int]  # line in the file; the header is line 1
    step: Mapped[int] = mapped_column(index=True)
    type: Mapped[str] = mapped_column(sa.String(10))
    amount: Mapped[float] = mapped_column(sa.Double)
    old_balance_org: Mapped[float] = mapped_column(sa.Double)
    old_balance_dest: Mapped[float] = mapped_column(sa.Double)
    origin_hash: Mapped[str] = mapped_column(sa.String(HASH_LENGTH))
    dest_hash: Mapped[str] = mapped_column(sa.String(HASH_LENGTH), index=True)
    fingerprint: Mapped[str] = mapped_column(sa.String(HASH_LENGTH), unique=True)  # finds duplicates


class Features(Base):
    """Model inputs of a transaction, stored once. Their source texts are in `model_versions.feature_sources`."""

    __tablename__ = "features"
    transaction_id: Mapped[int] = mapped_column(sa.ForeignKey("transactions.id"), primary_key=True)
    registry_version: Mapped[int]
    registry_sha256: Mapped[str] = mapped_column(sa.String(64))
    values: Mapped[dict] = mapped_column(sa.JSON)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (sa.UniqueConstraint("name", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(50))
    version: Mapped[str] = mapped_column(sa.String(50))
    sha256: Mapped[str] = mapped_column(sa.String(64))
    is_demo: Mapped[bool]
    calibration: Mapped[str | None] = mapped_column(sa.String(20))  # None: a rule has a rank but no estimate
    registry_version: Mapped[int]
    registry_sha256: Mapped[str] = mapped_column(sa.String(64))
    feature_sources: Mapped[dict] = mapped_column(sa.JSON)  # feature or rule -> where the value comes from
    training_steps: Mapped[list] = mapped_column(sa.JSON)
    registered_by: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class Score(Base):
    __tablename__ = "scores"
    transaction_id: Mapped[int] = mapped_column(sa.ForeignKey("transactions.id"), primary_key=True)
    model_version_id: Mapped[int] = mapped_column(sa.ForeignKey("model_versions.id"), primary_key=True)
    raw_score: Mapped[float] = mapped_column(sa.Double)  # orders the queue
    simulated_risk_estimate: Mapped[float | None] = mapped_column(sa.Double)  # only displayed


class Explanation(Base):
    """`base_value` plus all contributions equals the raw score."""

    __tablename__ = "explanations"
    __table_args__ = (sa.UniqueConstraint("transaction_id", "model_version_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(sa.ForeignKey("transactions.id"))
    model_version_id: Mapped[int] = mapped_column(sa.ForeignKey("model_versions.id"))
    base_value: Mapped[float] = mapped_column(sa.Double)
    items: Mapped[list] = mapped_column(sa.JSON)  # [[feature, value, contribution], ...]


class Policy(Base):
    """Which model orders the queue and how many cases per day (24 steps). The highest version is active."""

    __tablename__ = "policies"
    __table_args__ = (sa.CheckConstraint("reviews_per_day > 0", name="capacity_positive"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(unique=True)
    model_version_id: Mapped[int] = mapped_column(sa.ForeignKey("model_versions.id"))
    reviews_per_day: Mapped[int]
    note: Mapped[str] = mapped_column(sa.String(500), default="")
    created_by: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        one_of("status", STATUSES),
        sa.CheckConstraint("(status = 'new') = (assignee_id IS NULL)", name="assigned_unless_new"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(sa.ForeignKey("transactions.id"), unique=True)
    policy_id: Mapped[int] = mapped_column(sa.ForeignKey("policies.id"))
    status: Mapped[str] = mapped_column(sa.String(25), default="new", index=True)
    assignee_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id"), index=True)
    row_version: Mapped[int] = mapped_column(default=1)  # goes up with every change; finds conflicts
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class AssistantTranscript(Base):
    __tablename__ = "assistant_transcripts"
    __table_args__ = (one_of("source", ("model", "template")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(sa.ForeignKey("cases.id"), index=True)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    model_version_id: Mapped[int] = mapped_column(sa.ForeignKey("model_versions.id"))
    evidence_sha256: Mapped[str] = mapped_column(sa.String(64))
    source: Mapped[str] = mapped_column(sa.String(10))
    question: Mapped[str] = mapped_column(sa.Text)
    answer: Mapped[str] = mapped_column(sa.Text)
    llm: Mapped[str | None] = mapped_column(sa.String(100))  # the language model that was asked
    fallback: Mapped[str | None] = mapped_column(sa.String(50))  # why the fixed text was shown
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (one_of("from_status", STATUSES), one_of("to_status", STATUSES))
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(sa.ForeignKey("cases.id"), index=True)
    author_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    from_status: Mapped[str] = mapped_column(sa.String(25))
    to_status: Mapped[str] = mapped_column(sa.String(25))
    reason_code: Mapped[str] = mapped_column(sa.String(50))
    note: Mapped[str] = mapped_column(sa.Text, default="")
    model_version_id: Mapped[int] = mapped_column(sa.ForeignKey("model_versions.id"))
    policy_id: Mapped[int] = mapped_column(sa.ForeignKey("policies.id"))
    explanation_id: Mapped[int] = mapped_column(sa.ForeignKey("explanations.id"))
    transcript_id: Mapped[int | None] = mapped_column(sa.ForeignKey("assistant_transcripts.id"))
    corrects_id: Mapped[int | None] = mapped_column(sa.ForeignKey("decisions.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class AuditEntry(Base):
    __tablename__ = "audit_log"
    __table_args__ = (sa.Index(None, "entity", "entity_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    user_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id"))  # None: a failed login
    action: Mapped[str] = mapped_column(sa.String(50))
    entity: Mapped[str | None] = mapped_column(sa.String(50))
    entity_id: Mapped[int | None]
    details: Mapped[dict] = mapped_column(sa.JSON, default=dict)


class KnownDestination(Base):
    """First step in which a destination was seen, for the feature `dest_seen_before`."""

    __tablename__ = "known_destinations"
    __table_args__ = {"sqlite_with_rowid": False}  # half the size
    dest_hash: Mapped[str] = mapped_column(sa.String(HASH_LENGTH), primary_key=True)
    first_step: Mapped[int]


class AppState(Base):
    __tablename__ = "app_state"
    key: Mapped[str] = mapped_column(sa.String(50), primary_key=True)
    value: Mapped[str] = mapped_column(sa.String(200))
