"""Backend part of the journeys J1, J3, J4 and J6 of the proposal (P3.10). Only service functions, after login.

Through the screens: J1 in test_ui_pages.py, J2 and J6a in test_ui_assistant.py, J3 and J6c in test_ui.py.
"""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from conftest import USERS, as_csv

from fraudlens.db.schema import AuditEntry, Base
from fraudlens.ingest.validation import ImportRejected
from fraudlens.services.access import AccessDenied, login
from fraudlens.services.cases import get_case, list_queue
from fraudlens.services.decisions import ConflictError, assign_case, correct_decision, decide, take_case
from fraudlens.services.imports import check_transactions, import_transactions, list_imports
from fraudlens.services.models import list_models, list_policies, set_policy


def logins(app, passwords):
    return {name: login(app, name, passwords[name]) for name in USERS}


def everything(app) -> dict[str, list]:
    """All rows of all tables except the audit log."""
    with app.db.read() as session:
        tables = [t for t in Base.metadata.sorted_tables if t.name != "audit_log"]
        return {t.name: [tuple(map(str, r)) for r in session.execute(sa.select(t))] for t in tables}


def shown(case) -> int:
    return next(m.explanation_id for m in case.models if m.model_version_id == case.queue_model_version_id)


def with_bad_rows(batch):
    bad = batch.astype({"amount": object, "step": object}).copy()
    injected = {
        10: ("amount", -5),
        200: ("type", "REFUND"),
        201: ("step", 0),
        900: ("amount", "abc"),
        1499: ("step", 744),
    }
    for row, (column, value) in injected.items():
        bad.loc[bad.index[row], column] = value
    bad.loc[bad.index[50]] = bad.loc[bad.index[49]]  # a duplicate
    return bad, sorted([*(r + 2 for r in injected), 52])


def test_j1_import_and_score_a_batch(app, passwords, batch):
    who = logins(app, passwords)
    analyst, investigator = who["analyst"], who["investigator1"]
    assert list_queue(app, investigator).total == 0

    # 1. A file with errors: every injected row is reported with number and reason, and nothing is saved.
    bad, rows = with_bad_rows(batch)
    before = everything(app)
    report = check_transactions(app, analyst, as_csv(bad), "batch.csv")
    assert [b.row_number for b in report.bad_rows] == rows and all(b.reasons for b in report.bad_rows)
    with pytest.raises(ImportRejected) as error:
        import_transactions(app, analyst, as_csv(bad), "batch.csv")
    assert error.value.report.bad_rows == report.bad_rows
    assert everything(app) == before

    # 2. The corrected file: checked, saved, scored by all active models, and new cases are in the queue.
    assert check_transactions(app, analyst, as_csv(batch), "batch.csv").ok
    assert everything(app) == before  # checking saves nothing
    result = import_transactions(app, analyst, as_csv(batch), "batch.csv")
    active = [m for m in list_models(app, analyst) if m.active]
    assert len(result.models) == len(active) == 6
    page = list_queue(app, investigator)
    assert page.total == result.cases == 100 and {c.status for c in page.cases} == {"new"}
    scores = [c.raw_score for c in page.cases]
    assert scores == sorted(scores, reverse=True)
    case = get_case(app, investigator, page.cases[0].case_id)
    assert {m.model_version_id for m in case.models} == {m.id for m in active}
    summary = list_imports(app, analyst)[0]
    assert (summary.transactions, summary.cases, summary.imported_by) == (len(batch), 100, "analyst")
    assert set(summary.dropped_columns) == {"isFraud", "isFlaggedFraud", "newbalanceOrig", "newbalanceDest"}


@pytest.mark.parametrize(("answer", "note"), [("confirmed_suspicious", ""), ("returned", "please check the amounts")])
def test_j3_escalate_and_supervisor_review(full_app, passwords, answer, note):
    who = logins(full_app, passwords)
    one, two, boss, auditor = (who[n] for n in ("investigator1", "investigator2", "supervisor", "auditor"))

    # The investigator takes the first case and escalates it with a note.
    first = list_queue(full_app, one).cases[0]
    case = take_case(full_app, one, first.case_id, first.row_version)
    case = decide(
        full_app, one, case.case_id, case.row_version, "escalated", "account_drained", shown(case), "whole balance"
    )
    # The other investigator can no longer see it.
    assert case.case_id not in [c.case_id for c in list_queue(full_app, two, limit=500).cases]
    with pytest.raises(AccessDenied):
        get_case(full_app, two, case.case_id)

    # It is in the supervisor's escalation queue, with the note.
    waiting = list_queue(full_app, boss, statuses=["escalated"]).cases
    assert [c.case_id for c in waiting] == [case.case_id]
    seen = get_case(full_app, boss, case.case_id)
    assert seen.history[-1].note == "whole balance"
    decide(full_app, boss, seen.case_id, seen.row_version, answer, "account_drained", shown(seen), note)
    assert list_queue(full_app, boss, statuses=["escalated"]).total == 0

    # The history shows both actions in order with their authors, for the investigator and for the auditor.
    for reader in (one, auditor):
        history = get_case(full_app, reader, case.case_id).history
        assert [(h.author, h.action, h.to_status) for h in history] == [
            ("investigator1", "take_case", "in_review"),
            ("investigator1", "decide", "escalated"),
            ("supervisor", "decide", answer),
        ]
        assert history[1].at <= history[2].at and all(h.model and h.policy_version == 1 for h in history[1:])

    # Earlier entries cannot be edited: not by others, not by the auditor, and not with SQL.
    latest = get_case(full_app, boss, case.case_id)
    for reader in (boss, auditor, two):
        with pytest.raises(AccessDenied):
            correct_decision(
                full_app, reader, latest.history[1].decision_id, latest.row_version, "new_destination", "x"
            )
    with pytest.raises(sa.exc.IntegrityError, match="append-only"), full_app.db.write() as session:
        session.execute(sa.text("UPDATE decisions SET note = 'changed'"))
    assert get_case(full_app, boss, case.case_id).history == latest.history


def test_j6b_a_malformed_file_leaves_the_database_unchanged(full_app, passwords, batch):
    analyst = login(full_app, "analyst", passwords["analyst"])
    before = everything(full_app)
    lines = as_csv(batch).decode().splitlines()
    files = {
        b"": "Missing columns",
        b"PK\x03\x04\xff\xfe not a csv": "not UTF-8",
        "\n".join(line.replace("amount", "betrag") for line in lines[:5]).encode(): "Missing columns: amount",
        "\n".join([*lines[:3], lines[3].rsplit(",", 3)[0]]).encode(): "3 bad rows",  # 2 known, 1 cut off
        as_csv(batch): "1500 bad rows",  # the same file a second time
    }
    for content, message in files.items():
        with pytest.raises(ImportRejected, match=message) as error:
            import_transactions(full_app, analyst, content, "broken.csv")
        assert error.value.report.messages()
        assert everything(full_app) == before
    with full_app.db.read() as session:  # but every attempt is in the audit log
        failed = sa.select(sa.func.count(AuditEntry.id)).where(AuditEntry.action == "import_transactions.failed")
        assert session.scalar(failed) == len(files)


def test_j6c_a_decision_on_a_case_someone_else_just_closed(full_app, passwords):
    who = logins(full_app, passwords)
    one, two, boss = who["investigator1"], who["investigator2"], who["supervisor"]
    first = list_queue(full_app, one).cases[0]
    mine = take_case(full_app, one, first.case_id, first.row_version)
    # While investigator1 reads the case, the supervisor gives it to investigator2, who closes it.
    theirs = assign_case(full_app, boss, mine.case_id, mine.row_version, "investigator2")
    decide(full_app, two, mine.case_id, theirs.row_version, "cleared", "insufficient_evidence", shown(theirs), "ok")
    closed = get_case(full_app, boss, mine.case_id)
    with pytest.raises(ConflictError, match="not saved"):
        decide(full_app, one, mine.case_id, mine.row_version, "escalated", "new_destination", shown(mine), "too late")
    assert get_case(full_app, boss, mine.case_id) == closed  # nothing lost, nothing saved twice
    # A second window of the same person is shown the latest state.
    with pytest.raises(ConflictError) as error:
        decide(full_app, two, mine.case_id, theirs.row_version, "cleared", "insufficient_evidence", shown(theirs), "ok")
    assert error.value.latest == closed


def test_j4_change_capacity_and_model(full_app, passwords, batch):
    """Started: the policy itself. Cost and recall for each setting come with the console in Phase 4."""
    who = logins(full_app, passwords)
    boss, investigator = who["supervisor"], who["investigator1"]
    old = list_queue(full_app, boss, limit=500)
    rule = next(m for m in list_models(full_app, boss) if m.name == "rule_amount_only")
    for other in ("investigator1", "analyst", "auditor"):
        with pytest.raises(AccessDenied):
            set_policy(full_app, who[other], rule.id, 10)

    set_policy(full_app, boss, rule.id, 10, "fewer reviews this week")
    newest = list_policies(full_app, boss)[0]
    assert (newest.version, newest.model_name, newest.reviews_per_day) == (2, "rule_amount_only", 10)

    # The queue has the same cases, now in the order of the new policy's model.
    new = list_queue(full_app, investigator, limit=500)
    assert {c.case_id for c in new.cases} == {c.case_id for c in old.cases}
    order = [(-c.raw_score, -c.amount) for c in new.cases]
    assert order == sorted(order) and [c.case_id for c in new.cases] != [c.case_id for c in old.cases]

    # The next import opens 10 cases per day, and 5 for the last half day. Every case shows the policy that opened it.
    later = batch.assign(step=batch["step"] + 72)
    assert import_transactions(full_app, who["analyst"], as_csv(later), "later.csv").cases == 10 + 10 + 5
    opened = {c.case_id for c in list_queue(full_app, boss, limit=500).cases} - {c.case_id for c in old.cases}
    assert {get_case(full_app, boss, i).policy_version for i in opened} == {2}
    assert get_case(full_app, boss, old.cases[0].case_id).policy_version == 1
