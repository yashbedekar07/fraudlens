"""First schema, with triggers that make history append-only."""

import sqlalchemy as sa
from alembic import op

from fraudlens.db.schema import UTCDateTime

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Written out here on purpose: a migration must not change when schema.py changes later.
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


def _protect_sqlite(table: str) -> None:
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
            f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
        )


def _protect_sqlite_replace(table: str, taken: str) -> None:
    """INSERT OR REPLACE deletes the old row without the DELETE trigger, unless recursive_triggers is on."""
    op.execute(
        f"CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table} "
        f"WHEN EXISTS (SELECT 1 FROM {table} WHERE {taken}) "
        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
    )


def _protect_postgresql(table: str) -> None:
    op.execute(
        f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON {table} "
        "FOR EACH STATEMENT EXECUTE FUNCTION fraudlens_append_only()"
    )


def upgrade() -> None:
    op.create_table(
        "app_state",
        sa.Column("key", sa.String(length=50), nullable=False),
        sa.Column("value", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_app_state")),
    )
    op.create_table(
        "known_destinations",
        sa.Column("dest_hash", sa.String(length=32), nullable=False),
        sa.Column("first_step", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("dest_hash", name=op.f("pk_known_destinations")),
        sqlite_with_rowid=False,
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "role IN ('investigator', 'supervisor', 'analyst', 'auditor')", name=op.f("ck_users_role_known")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("at", UTCDateTime(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("entity", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_audit_log_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index(op.f("ix_audit_log_entity_entity_id"), "audit_log", ["entity", "entity_id"], unique=False)
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("first_step", sa.Integer(), nullable=False),
        sa.Column("last_step", sa.Integer(), nullable=False),
        sa.Column("dropped_columns", sa.JSON(), nullable=False),
        sa.Column("imported_by", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["imported_by"], ["users.id"], name=op.f("fk_import_batches_imported_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_batches")),
    )
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("calibration", sa.String(length=20), nullable=True),
        sa.Column("registry_version", sa.Integer(), nullable=False),
        sa.Column("registry_sha256", sa.String(length=64), nullable=False),
        sa.Column("feature_sources", sa.JSON(), nullable=False),
        sa.Column("training_steps", sa.JSON(), nullable=False),
        sa.Column("registered_by", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["registered_by"], ["users.id"], name=op.f("fk_model_versions_registered_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_versions")),
        sa.UniqueConstraint("name", "version", name=op.f("uq_model_versions_name_version")),
    )
    op.create_table(
        "policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=False),
        sa.Column("reviews_per_day", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("reviews_per_day > 0", name=op.f("ck_policies_capacity_positive")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_policies_created_by")),
        sa.ForeignKeyConstraint(["model_version_id"], ["model_versions.id"], name=op.f("fk_policies_model_version_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policies")),
        sa.UniqueConstraint("version", name=op.f("uq_policies_version")),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.Double(), nullable=False),
        sa.Column("old_balance_org", sa.Double(), nullable=False),
        sa.Column("old_balance_dest", sa.Double(), nullable=False),
        sa.Column("origin_hash", sa.String(length=32), nullable=False),
        sa.Column("dest_hash", sa.String(length=32), nullable=False),
        sa.Column("fingerprint", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "type IN ('CASH_IN', 'CASH_OUT', 'DEBIT', 'PAYMENT', 'TRANSFER')", name=op.f("ck_transactions_type_known")
        ),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_transactions_amount_not_negative")),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], name=op.f("fk_transactions_batch_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
        sa.UniqueConstraint("batch_id", "row_number", name=op.f("uq_transactions_batch_id_row_number")),
        sa.UniqueConstraint("fingerprint", name=op.f("uq_transactions_fingerprint")),
    )
    op.create_index(op.f("ix_transactions_dest_hash"), "transactions", ["dest_hash"], unique=False)
    op.create_index(op.f("ix_transactions_step"), "transactions", ["step"], unique=False)
    op.create_table(
        "cases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("policy_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=25), nullable=False),
        sa.Column("assignee_id", sa.Integer(), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("(status = 'new') = (assignee_id IS NULL)", name=op.f("ck_cases_assigned_unless_new")),
        sa.CheckConstraint(
            "status IN ('new', 'in_review', 'cleared', 'escalated', 'confirmed_suspicious', 'returned')",
            name=op.f("ck_cases_status_known"),
        ),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"], name=op.f("fk_cases_assignee_id")),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], name=op.f("fk_cases_policy_id")),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name=op.f("fk_cases_transaction_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cases")),
        sa.UniqueConstraint("transaction_id", name=op.f("uq_cases_transaction_id")),
    )
    op.create_index(op.f("ix_cases_assignee_id"), "cases", ["assignee_id"], unique=False)
    op.create_index(op.f("ix_cases_status"), "cases", ["status"], unique=False)
    op.create_table(
        "explanations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=False),
        sa.Column("base_value", sa.Double(), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["model_version_id"], ["model_versions.id"], name=op.f("fk_explanations_model_version_id")
        ),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name=op.f("fk_explanations_transaction_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_explanations")),
        sa.UniqueConstraint(
            "transaction_id", "model_version_id", name=op.f("uq_explanations_transaction_id_model_version_id")
        ),
    )
    op.create_table(
        "features",
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("registry_version", sa.Integer(), nullable=False),
        sa.Column("registry_sha256", sa.String(length=64), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name=op.f("fk_features_transaction_id")),
        sa.PrimaryKeyConstraint("transaction_id", name=op.f("pk_features")),
    )
    op.create_table(
        "scores",
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=False),
        sa.Column("raw_score", sa.Double(), nullable=False),
        sa.Column("simulated_risk_estimate", sa.Double(), nullable=True),
        sa.ForeignKeyConstraint(["model_version_id"], ["model_versions.id"], name=op.f("fk_scores_model_version_id")),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name=op.f("fk_scores_transaction_id")),
        sa.PrimaryKeyConstraint("transaction_id", "model_version_id", name=op.f("pk_scores")),
    )
    op.create_table(
        "assistant_transcripts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=False),
        sa.Column("evidence_sha256", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("source IN ('model', 'template')", name=op.f("ck_assistant_transcripts_source_known")),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_assistant_transcripts_case_id")),
        sa.ForeignKeyConstraint(
            ["model_version_id"], ["model_versions.id"], name=op.f("fk_assistant_transcripts_model_version_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_assistant_transcripts_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_transcripts")),
    )
    op.create_index(op.f("ix_assistant_transcripts_case_id"), "assistant_transcripts", ["case_id"], unique=False)
    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=25), nullable=False),
        sa.Column("to_status", sa.String(length=25), nullable=False),
        sa.Column("reason_code", sa.String(length=50), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=False),
        sa.Column("policy_id", sa.Integer(), nullable=False),
        sa.Column("explanation_id", sa.Integer(), nullable=False),
        sa.Column("transcript_id", sa.Integer(), nullable=True),
        sa.Column("corrects_id", sa.Integer(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "from_status IN ('new', 'in_review', 'cleared', 'escalated', 'confirmed_suspicious', 'returned')",
            name=op.f("ck_decisions_from_status_known"),
        ),
        sa.CheckConstraint(
            "to_status IN ('new', 'in_review', 'cleared', 'escalated', 'confirmed_suspicious', 'returned')",
            name=op.f("ck_decisions_to_status_known"),
        ),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], name=op.f("fk_decisions_author_id")),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_decisions_case_id")),
        sa.ForeignKeyConstraint(["corrects_id"], ["decisions.id"], name=op.f("fk_decisions_corrects_id")),
        sa.ForeignKeyConstraint(["explanation_id"], ["explanations.id"], name=op.f("fk_decisions_explanation_id")),
        sa.ForeignKeyConstraint(
            ["model_version_id"], ["model_versions.id"], name=op.f("fk_decisions_model_version_id")
        ),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], name=op.f("fk_decisions_policy_id")),
        sa.ForeignKeyConstraint(
            ["transcript_id"], ["assistant_transcripts.id"], name=op.f("fk_decisions_transcript_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
        sa.UniqueConstraint("corrects_id", name=op.f("uq_decisions_corrects_id")),
    )
    op.create_index(op.f("ix_decisions_case_id"), "decisions", ["case_id"], unique=False)

    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in APPEND_ONLY:
            _protect_sqlite(table)
        _protect_sqlite_replace("decisions", "id = NEW.id OR corrects_id = NEW.corrects_id")
        _protect_sqlite_replace("audit_log", "id = NEW.id")
    elif dialect == "postgresql":
        op.execute(
            "CREATE FUNCTION fraudlens_append_only() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$"
        )
        for table in APPEND_ONLY:
            _protect_postgresql(table)
    else:
        raise NotImplementedError(f"no append-only triggers for {dialect}")


def downgrade() -> None:
    op.drop_index(op.f("ix_decisions_case_id"), table_name="decisions")
    op.drop_table("decisions")
    op.drop_index(op.f("ix_assistant_transcripts_case_id"), table_name="assistant_transcripts")
    op.drop_table("assistant_transcripts")
    op.drop_table("scores")
    op.drop_table("features")
    op.drop_table("explanations")
    op.drop_index(op.f("ix_cases_status"), table_name="cases")
    op.drop_index(op.f("ix_cases_assignee_id"), table_name="cases")
    op.drop_table("cases")
    op.drop_index(op.f("ix_transactions_step"), table_name="transactions")
    op.drop_index(op.f("ix_transactions_dest_hash"), table_name="transactions")
    op.drop_table("transactions")
    op.drop_table("policies")
    op.drop_table("model_versions")
    op.drop_table("import_batches")
    op.drop_index(op.f("ix_audit_log_entity_entity_id"), table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("users")
    op.drop_table("known_destinations")
    op.drop_table("app_state")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION fraudlens_append_only()")
