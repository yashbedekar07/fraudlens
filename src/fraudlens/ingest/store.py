"""Save a checked file and keep the destination history. All functions work inside the caller's transaction."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy.orm import Session

from fraudlens.db.schema import AppState, ImportBatch, KnownDestination, Transaction
from fraudlens.ingest.pseudonyms import Pseudonymizer, SecretError
from fraudlens.ingest.validation import ACCOUNTS, COLUMNS, BadRow, ImportRejected, Report

CHUNK = 10_000  # values in one IN (...) list
KEY_CHECK = "id_key_check"
HISTORY_UNTIL = "history_until"  # every step up to this one is in known_destinations


def chunks(values: Sequence, size: int = CHUNK) -> Iterator[Sequence]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def check_key(session: Session, pseudonyms: Pseudonymizer) -> None:
    """The first use fixes the key of a database. A different key later is an error."""
    state = session.get(AppState, KEY_CHECK)
    if state is None:
        session.add(AppState(key=KEY_CHECK, value=pseudonyms.key_check()))
        session.flush()
    elif state.value != pseudonyms.key_check():
        raise SecretError("FRAUDLENS_ID_SECRET is not the key this database was created with")


def hide_accounts(table: pd.DataFrame, pseudonyms: Pseudonymizer) -> pd.DataFrame:
    """Same rows with hashed account IDs and a fingerprint; the real IDs are gone afterwards."""
    out = table.copy()
    out["fingerprint"] = [
        pseudonyms.fingerprint(row) for row in table[list(COLUMNS)].itertuples(index=False, name=None)
    ]
    for column in ACCOUNTS:
        out[column] = pseudonyms.accounts(table[column])
    return out


def reject_known_rows(session: Session, hidden: pd.DataFrame, report: Report) -> None:
    """Add rows that were already imported to the report."""
    known: set[str] = set()
    for part in chunks(hidden["fingerprint"].tolist()):
        known.update(session.scalars(sa.select(Transaction.fingerprint).where(Transaction.fingerprint.in_(part))))
    again = hidden["row_number"][hidden["fingerprint"].isin(known)]
    listed = {b.row_number for b in report.bad_rows}
    new = [BadRow(int(n), ("was already imported",)) for n in again if n not in listed]
    report.bad_rows = sorted([*report.bad_rows, *new], key=lambda b: b.row_number)


# ----------------------------------------------------------------------------- destination history
def history_until(session: Session) -> int:
    state = session.get(AppState, HISTORY_UNTIL)
    return int(state.value) if state else 0


def _set_history_until(session: Session, step: int) -> None:
    session.merge(AppState(key=HISTORY_UNTIL, value=str(step)))


def _first_steps(session: Session, hashes: Sequence[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for part in chunks(hashes):
        query = sa.select(KnownDestination.dest_hash, KnownDestination.first_step)
        found.update(session.execute(query.where(KnownDestination.dest_hash.in_(part))).all())
    return found


def seen_before_file(session: Session, hidden: pd.DataFrame) -> np.ndarray:
    """True if the destination is known from a strictly earlier step. The same step never counts."""
    known = _first_steps(session, hidden["nameDest"].unique().tolist())
    first = hidden["nameDest"].map(known).to_numpy(dtype=float, na_value=np.inf)
    return first < hidden["step"].to_numpy()


def remember(session: Session, first_steps: dict[str, int]) -> None:
    """Add destinations (hash -> first step), or move their first step back if this one is earlier."""
    known = (
        _first_steps(session, list(first_steps))
        if session.scalar(sa.select(KnownDestination.dest_hash).limit(1))
        else {}
    )
    new = [{"dest_hash": h, "first_step": s} for h, s in first_steps.items() if h not in known]
    for part in chunks(new, 200_000):
        session.connection().execute(sa.insert(KnownDestination.__table__), part)
    earlier = [{"h": h, "s": s} for h, s in first_steps.items() if h in known and s < known[h]]
    if earlier:
        table = KnownDestination.__table__
        change = sa.update(table).where(table.c.dest_hash == sa.bindparam("h")).values(first_step=sa.bindparam("s"))
        session.connection().execute(change, earlier)


def load_history(session: Session, rows: pd.DataFrame, pseudonyms: Pseudonymizer, until: int) -> int:
    """Fill the history from earlier periods (columns step and nameDest, complete from step 1 to `until`)."""
    if rows["step"].min() < 1 or rows["step"].max() > until:
        raise ValueError(f"history rows must lie in steps 1 to {until}")
    if session.scalar(sa.select(sa.func.count(ImportBatch.id))):
        raise ValueError("load the history before the first import; saved scores would not change any more")
    check_key(session, pseudonyms)
    first = rows.groupby("nameDest", sort=False)["step"].min()
    remember(session, dict(zip(pseudonyms.accounts(first.index), map(int, first), strict=True)))
    _set_history_until(session, until)
    return len(first)


# ----------------------------------------------------------------------------- saving a file
def save_transactions(session: Session, hidden: pd.DataFrame, report: Report, user_id: int) -> tuple[ImportBatch, list]:
    """Insert the batch and its rows. Returns the batch and the database ID of every row, in row order."""
    if not report.ok:
        raise ImportRejected(report)
    batch = ImportBatch(
        file_name=report.file_name,
        file_sha256=report.file_sha256,
        row_count=len(hidden),
        first_step=int(hidden["step"].min()),
        last_step=int(hidden["step"].max()),
        dropped_columns=report.dropped_columns,
        imported_by=user_id,
    )
    session.add(batch)
    session.flush()
    names = {
        "row_number": "row_number",
        "step": "step",
        "type": "type",
        "amount": "amount",
        "oldbalanceOrg": "old_balance_org",
        "oldbalanceDest": "old_balance_dest",
        "nameOrig": "origin_hash",
        "nameDest": "dest_hash",
        "fingerprint": "fingerprint",
    }
    rows = hidden[list(names)].rename(columns=names).assign(batch_id=batch.id).to_dict("records")
    session.connection().execute(sa.insert(Transaction.__table__), rows)
    stored = session.execute(sa.select(Transaction.row_number, Transaction.id).where(Transaction.batch_id == batch.id))
    ids = dict(stored.all())
    return batch, [ids[n] for n in hidden["row_number"]]


def update_history(session: Session, hidden: pd.DataFrame, report: Report) -> None:
    """Call after the features are built. Warns when the history around this file is not complete."""
    until, first, last = history_until(session), int(hidden["step"].min()), int(hidden["step"].max())
    if first > until + 1:
        report.warnings.append(
            f"Steps {until + 1} to {first - 1} were never loaded, so 'destination seen before' can be 0 by mistake."
        )
    else:
        _set_history_until(session, max(until, last))
    if first < until:
        report.warnings.append(
            f"The file starts at step {first}, but step {until} is already loaded. Saved scores of later steps are "
            "not changed by this file."
        )
    firsts = hidden.groupby("nameDest", sort=False)["step"].min()
    remember(session, dict(zip(firsts.index, map(int, firsts), strict=True)))
