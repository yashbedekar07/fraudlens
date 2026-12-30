"""Import of transaction files."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from fraudlens.db.schema import Case, ImportBatch, Transaction, User
from fraudlens.ingest.store import check_key
from fraudlens.ingest.validation import Report
from fraudlens.redaction import redact
from fraudlens.scoring import pipeline
from fraudlens.scoring.pipeline import ImportResult
from fraudlens.services.access import ANALYST, AUDITOR, SUPERVISOR, Context, service


@dataclass(frozen=True)
class ImportSummary:
    batch_id: int
    file_name: str
    transactions: int
    cases: int
    first_step: int
    last_step: int
    dropped_columns: tuple[str, ...]
    imported_by: str
    created_at: datetime


@service(ANALYST)
def check_transactions(ctx: Context, content: bytes, file_name: str) -> Report:
    """The validation report without saving anything."""
    return pipeline.check_file(ctx.session, content, redact(file_name)[:200], ctx.app.pseudonyms)[1]


@service(ANALYST, writes=True)
def import_transactions(ctx: Context, content: bytes, file_name: str) -> ImportResult:
    """Check, save, score and open cases. Raises ImportRejected with the report if any row is bad."""
    check_key(ctx.session, ctx.app.pseudonyms)
    result = pipeline.import_file(
        ctx.session, content, redact(file_name)[:200], ctx.app.pseudonyms, ctx.app.registry_root, ctx.user.id
    )
    ctx.audit("import", "import_batches", result.batch_id, transactions=result.transactions, cases=result.cases)
    return result


@service(ANALYST, SUPERVISOR, AUDITOR)
def list_imports(ctx: Context) -> list[ImportSummary]:
    cases = (
        sa.select(sa.func.count(Case.id))
        .join(Transaction, Transaction.id == Case.transaction_id)
        .where(Transaction.batch_id == ImportBatch.id)
        .scalar_subquery()
    )
    query = sa.select(ImportBatch, User.username, cases).join(User).order_by(ImportBatch.id.desc())
    return [
        ImportSummary(
            b.id, b.file_name, b.row_count, n, b.first_step, b.last_step, tuple(b.dropped_columns), name, b.created_at
        )
        for b, name, n in ctx.session.execute(query)
    ]
