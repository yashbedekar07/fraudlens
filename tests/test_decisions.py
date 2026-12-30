"""Workflow, reason codes, history and conflicts (P3.8)."""

from __future__ import annotations

import itertools
import threading

import pytest
import sqlalchemy as sa

from fraudlens.db.engine import Database
from fraudlens.db.schema import STATUSES, AuditEntry, Case, Decision, Policy
from fraudlens.services.access import AccessDenied, App
from fraudlens.services.cases import get_case, list_queue
from fraudlens.services.decisions import (
    REASONS,
    STATUS_LABELS,
    ConflictError,
    NotAllowed,
    assign_case,
    correct_decision,
    decide,
    resume_case,
    take_case,
)


@pytest.fixture
def people(actors):
    return actors["investigator1"], actors["investigator2"], actors["supervisor"]


def new_case(app, actor):
    return get_case(app, actor, list_queue(app, actor, statuses=["new"]).cases[0].case_id)


def shown(case) -> int:
    """The explanation of the model that put the case in the queue."""
    return next(m.explanation_id for m in case.models if m.model_version_id == case.queue_model_version_id)


def move(app, actor, case, to_status, reason="insufficient_evidence", note="a note"):
    return decide(app, actor, case.case_id, case.row_version, to_status, reason, shown(case), note)


def decisions(app) -> list[Decision]:
    with app.db.read() as session:
        return list(session.scalars(sa.select(Decision).order_by(Decision.id)))


def put_into(app, people, status):
    """A case in the given status, and assigned to investigator1 unless it is new."""
    one, _, boss = people
    case = new_case(app, one)
    path = {"new": [], "in_review": [], "cleared": [(one, "cleared")], "escalated": [(one, "escalated")]}
    path["confirmed_suspicious"] = [(one, "escalated"), (boss, "confirmed_suspicious")]
    path["returned"] = [(one, "escalated"), (boss, "returned")]
    if status != "new":
        case = take_case(app, one, case.case_id, case.row_version)
    for actor, to in path[status]:
        case = move(app, actor, case, to)
    assert case.status == status
    return case


# ----------------------------------------------------------------------------- workflow
@pytest.mark.parametrize("status", STATUSES)
def test_only_the_planned_changes_are_possible(full_app, people, status):
    one, _, boss = people
    allowed = {
        ("in_review", "cleared", "investigator"),
        ("in_review", "escalated", "investigator"),
        ("escalated", "confirmed_suspicious", "supervisor"),
        ("escalated", "returned", "supervisor"),
    }
    case = put_into(full_app, people, status)
    before = len(decisions(full_app))
    for to, actor in itertools.product((*STATUSES, "closed"), (one, boss)):
        if (status, to, actor.role) not in allowed:
            with pytest.raises(NotAllowed):
                move(full_app, actor, case, to)
    if status != "new":
        with pytest.raises(NotAllowed):
            take_case(full_app, one, case.case_id, case.row_version)
    if status != "returned":
        with pytest.raises(NotAllowed):
            resume_case(full_app, one, case.case_id, case.row_version)
    if status not in ("new", "in_review", "returned"):
        with pytest.raises(NotAllowed):
            assign_case(full_app, boss, case.case_id, case.row_version, "investigator2")
    assert get_case(full_app, boss, case.case_id) == case  # nothing changed
    assert len(decisions(full_app)) == before


def test_a_decision_stores_everything_needed_to_audit_it(full_app, people):
    one, _, _ = people
    case = put_into(full_app, people, "in_review")
    other_model = next(m for m in case.models if m.name == "logistic_with_drain")
    after = decide(
        full_app, one, case.case_id, case.row_version, "cleared", "consistent_with_past_behaviour",
        other_model.explanation_id, "  usual payment  ",
    )  # fmt: skip
    saved = decisions(full_app)[-1]
    with full_app.db.read() as session:
        policy = session.get(Case, case.case_id).policy_id
        assert session.get(Policy, policy).version == case.policy_version
        audit = session.scalar(sa.select(AuditEntry).order_by(AuditEntry.id.desc()).limit(1))
    assert (saved.author_id, saved.from_status, saved.to_status) == (one.user_id, "in_review", "cleared")
    assert (saved.reason_code, saved.note) == ("consistent_with_past_behaviour", "usual payment")
    assert saved.explanation_id == other_model.explanation_id
    assert saved.model_version_id == other_model.model_version_id and saved.policy_id == policy
    assert saved.created_at.tzinfo is not None
    assert audit.details["model_version_id"] == saved.model_version_id and audit.details["policy_id"] == policy
    assert after.history[-1].model.startswith("logistic_with_drain demo-")


def test_wrong_input_is_refused(full_app, people):
    one, _, _ = people
    case = put_into(full_app, people, "in_review")
    stranger = get_case(full_app, one, list_queue(full_app, one, statuses=["new"]).cases[0].case_id)
    wrong = [
        ("cleared", "rapid_transfer_then_cash_out", shown(case), "", "unknown reason"),
        ("escalated", "new_destination", shown(case), "  ", "note is required"),
        ("cleared", "new_destination", shown(case), "x" * 2001, "longer than"),
        ("cleared", "new_destination", shown(stranger), "", "explanation does not belong"),
        ("cleared", "new_destination", 10**9, "", "explanation does not belong"),
    ]
    for to, reason, explanation, note, message in wrong:
        with pytest.raises(NotAllowed, match=message):
            decide(full_app, one, case.case_id, case.row_version, to, reason, explanation, note)
    with pytest.raises(NotAllowed, match="transcript"):
        decide(full_app, one, case.case_id, case.row_version, "cleared", "new_destination", shown(case), "", 1)
    assert decisions(full_app) == []


def test_reason_codes_and_labels():
    assert set(REASONS) == {
        "unusual_amount", "account_drained", "new_destination", "consistent_with_past_behaviour",
        "insufficient_evidence", "data_quality_issue",
    }  # fmt: skip
    assert set(STATUS_LABELS) == set(STATUSES)
    assert "simulated" in STATUS_LABELS["confirmed_suspicious"]


def test_only_the_assigned_investigator_decides(full_app, people, actors):
    _, two, boss = people
    case = put_into(full_app, people, "in_review")
    with pytest.raises(AccessDenied):
        move(full_app, two, case, "cleared")
    moved = assign_case(full_app, boss, case.case_id, case.row_version, "investigator2")
    assert moved.assignee == "investigator2" and moved.status == "in_review"
    assert move(full_app, two, moved, "cleared").status == "cleared"
    fresh = new_case(full_app, boss)
    for name in ("supervisor", "auditor", "nobody"):
        with pytest.raises(NotAllowed, match="active investigator"):
            assign_case(full_app, boss, fresh.case_id, fresh.row_version, name)


# ----------------------------------------------------------------------------- corrections
def test_a_correction_adds_a_row_and_keeps_the_old_one(full_app, people):
    one, two, boss = people
    case = put_into(full_app, people, "cleared")
    first = case.history[-1]
    fixed = correct_decision(full_app, one, first.decision_id, case.row_version, "data_quality_issue", "typo")
    assert [(h.action, h.reason_code, h.note) for h in fixed.history] == [
        ("take_case", None, ""),
        ("decide", "insufficient_evidence", "a note"),
        ("correct_decision", "data_quality_issue", "typo"),
    ]
    assert fixed.history[-1].corrects_id == first.decision_id and fixed.status == "cleared"
    for actor in (two, boss):
        with pytest.raises(AccessDenied):
            correct_decision(full_app, actor, first.decision_id, fixed.row_version, "new_destination", "x")
    with pytest.raises(NotAllowed, match="already corrected"):
        correct_decision(full_app, one, first.decision_id, fixed.row_version, "new_destination", "x")
    with pytest.raises(ConflictError):
        correct_decision(full_app, one, fixed.history[-1].decision_id, case.row_version, "new_destination", "x")


# ----------------------------------------------------------------------------- conflicts
def test_an_old_screen_gets_a_conflict_with_the_latest_state(full_app, people):
    one, two, _ = people
    seen_by_two = new_case(full_app, two)
    case = take_case(full_app, one, seen_by_two.case_id, seen_by_two.row_version)
    with pytest.raises(ConflictError, match="someone else.*not saved") as error:
        take_case(full_app, two, seen_by_two.case_id, seen_by_two.row_version)
    assert error.value.latest is None  # the case is not theirs, so no details
    done = move(full_app, one, case, "cleared")
    with pytest.raises(ConflictError, match="now: Cleared") as error:  # the same person in a second window
        move(full_app, one, case, "escalated")
    assert error.value.latest == done
    assert len(decisions(full_app)) == 1


@pytest.mark.parametrize("situation", ["take", "decide"])
def test_two_people_at_the_same_moment_on_two_connections(full_app, people, situation):
    """Two databases objects with their own connections, started together, many times."""
    one, two, boss = people
    apps = [App(Database(str(full_app.db.url)), full_app.pseudonyms, full_app.registry_root) for _ in range(2)]
    rounds = 10
    for _ in range(rounds):
        if situation == "take":
            case = new_case(full_app, one)
            calls = [
                lambda a, c=case: take_case(a, one, c.case_id, c.row_version),
                lambda a, c=case: take_case(a, two, c.case_id, c.row_version),
            ]
        else:
            case = put_into(full_app, people, "escalated")
            calls = [
                lambda a, c=case: move(a, boss, c, "confirmed_suspicious", note="first"),
                lambda a, c=case: move(a, boss, c, "returned", note="second"),
            ]
        results: list = [None, None]
        start = threading.Barrier(2)

        def work(i, call, results=results, start=start):
            start.wait()
            try:
                results[i] = call(apps[i])
            except Exception as error:
                results[i] = error

        threads = [threading.Thread(target=work, args=(i, call)) for i, call in enumerate(calls)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        lost = [r for r in results if isinstance(r, Exception)]
        won = [r for r in results if not isinstance(r, Exception)]
        assert len(won) == 1 and [type(e) for e in lost] == [ConflictError], results
        after = get_case(full_app, boss, case.case_id)
        assert after == won[0]
        assert after.row_version == case.row_version + 1  # changed exactly once
    if situation == "decide":
        assert len(decisions(full_app)) == 2 * rounds  # one escalation and one answer per case
    with full_app.db.read() as session:
        failed = sa.select(sa.func.count(AuditEntry.id)).where(AuditEntry.action.like("%.failed"))
        assert session.scalar(failed) == rounds  # the refused attempt is on record
    for a in apps:
        a.db.close()


def test_a_returned_case_can_be_reviewed_again(full_app, people):
    one, two, boss = people
    case = put_into(full_app, people, "returned")
    with pytest.raises(AccessDenied):
        resume_case(full_app, two, case.case_id, case.row_version)
    again = resume_case(full_app, one, case.case_id, case.row_version)
    assert again.status == "in_review" and again.assignee == "investigator1"
    assert again.history[-1].action == "resume_case"
    assert move(full_app, one, again, "cleared").status == "cleared"
    # The supervisor can also give a returned case to someone else.
    other = put_into(full_app, people, "returned")
    moved = assign_case(full_app, boss, other.case_id, other.row_version, "investigator2")
    assert (moved.status, moved.assignee) == ("in_review", "investigator2")
