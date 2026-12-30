"""From a file to cases in the queue, inside one transaction: either everything is saved or nothing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from fraudlens.ingest import store
from fraudlens.ingest.pseudonyms import Pseudonymizer
from fraudlens.ingest.validation import ImportRejected, Report, parse
from fraudlens.scoring import models, queue, score


@dataclass(frozen=True)
class ImportResult:
    batch_id: int
    transactions: int
    cases: int
    models: tuple[str, ...]
    report: Report


def check_file(session: Session, content: bytes, file_name: str, pseudonyms: Pseudonymizer):
    """(rows with hashed accounts, report). Saves nothing."""
    table, report = parse(content, file_name)
    if report.file_errors:
        return table, report
    hidden = store.hide_accounts(table, pseudonyms)
    store.reject_known_rows(session, hidden, report)
    return hidden, report


def import_file(
    session: Session, content: bytes, file_name: str, pseudonyms: Pseudonymizer, registry_root: Path, user_id: int
) -> ImportResult:
    store.check_key(session, pseudonyms)
    hidden, report = check_file(session, content, file_name, pseudonyms)
    if not report.ok:
        raise ImportRejected(report)
    policy = models.active_policy(session)
    if policy is None:
        raise queue.PolicyError("there is no policy yet; register the models and add a policy first")
    loaded = [models.load(row, registry_root) for row in models.active_versions(session)]

    X = score.app_features(hidden, store.seen_before_file(session, hidden))
    batch, ids = store.save_transactions(session, hidden, report, user_id)
    score.save_features(session, ids, X)
    cases = 0
    for model in loaded:
        raw = score.save_scores(session, ids, X, model)
        if model.row.id == policy.model_version_id:
            cases = queue.open_cases(session, hidden, ids, raw, model, policy)
    store.update_history(session, hidden, report)
    names = tuple(f"{m.row.name} {m.row.version}" for m in loaded)
    return ImportResult(batch.id, len(ids), cases, names, report)
