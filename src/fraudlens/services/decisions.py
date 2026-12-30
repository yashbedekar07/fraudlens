"""Taking, assigning and deciding cases (P3.8).

    new -> in_review -> cleared
                     -> escalated -> confirmed_suspicious (simulated)
                                  -> returned -> in_review

Every other change is refused. "Confirmed suspicious" is a simulated outcome about a transaction. It triggers no
action and says nothing about the account holder.

Two people on the same case: every change must name the `row_version` the user saw. If the case has changed since,
the change is refused with a ConflictError that contains the latest state, and nothing is saved.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlalchemy as sa

from fraudlens.db.schema import AssistantTranscript, Case, Decision, Explanation, User, utc_now
from fraudlens.services.access import INVESTIGATOR, SUPERVISOR, AccessDenied, Actor, Context, may, service
from fraudlens.services.assistant import save_answer
from fraudlens.services.cases import CaseView, HistoryEntry, case_view, visible, visible_case

STATUS_LABELS = {
    "new": "New",
    "in_review": "In review",
    "cleared": "Cleared",
    "escalated": "Escalated",
    "confirmed_suspicious": "Confirmed suspicious (simulated)",
    "returned": "Returned",
}
REASONS = {
    "unusual_amount": "Unusual amount for this account",
    "account_drained": "Account drained",
    "new_destination": "New destination",
    "consistent_with_past_behaviour": "Consistent with past behaviour",
    "insufficient_evidence": "Insufficient evidence",
    "data_quality_issue": "Data quality issue",
}  # "Rapid transfer-then-cash-out" is left out: PaySim has no such chain between accounts.

# (from, to) -> who decides. Moving to in_review is not a decision; it happens in take_case, resume_case and
# assign_case.
DECISIONS = {
    ("in_review", "cleared"): INVESTIGATOR,
    ("in_review", "escalated"): INVESTIGATOR,
    ("escalated", "confirmed_suspicious"): SUPERVISOR,
    ("escalated", "returned"): SUPERVISOR,
}
ASSIGNABLE = ("new", "in_review", "returned")
NOTE_REQUIRED = ("escalated", "returned")  # the next person must know why
MAX_NOTE = 2000


class ConflictError(RuntimeError):
    """Someone changed the case after this user opened it. Nothing was saved."""

    def __init__(self, latest: CaseView | None) -> None:
        self.latest = latest  # None if the user may not see the case any more
        state = f"It is now: {STATUS_LABELS[latest.status]}." if latest else "It is now assigned to someone else."
        super().__init__(f"This case was changed by someone else. {state} Your change was not saved.")


class NotAllowed(ValueError):
    """The change is not part of the workflow, or something is missing."""


@dataclass(frozen=True)
class Actions:
    """What a screen should offer this user for this case. Every service checks it again before a change."""

    take: bool
    resume: bool
    assign: bool
    decide: tuple[str, ...]  # the statuses the user can choose
    correct: HistoryEntry | None  # the user's newest entry that was not corrected yet
    ask: bool  # the assistant


def available_actions(actor: Actor, case: CaseView) -> Actions:
    corrected = {h.corrects_id for h in case.history}
    own = [h for h in case.history if h.author == actor.username and h.decision_id and h.decision_id not in corrected]
    return Actions(
        take=case.status == "new" and may(actor, take_case),
        resume=case.status == "returned" and may(actor, resume_case),
        assign=case.status in ASSIGNABLE and may(actor, assign_case),
        decide=tuple(to for (start, to), role in DECISIONS.items() if (start, role) == (case.status, actor.role)),
        correct=own[-1] if own and may(actor, correct_decision) else None,
        ask=may(actor, save_answer),
    )


def _open_for_change(ctx: Context, case_id: int, row_version: int) -> Case:
    case = ctx.session.scalar(sa.select(Case).where(Case.id == case_id, visible(ctx.user)))
    if case is None:
        current = ctx.session.scalar(sa.select(Case.row_version).where(Case.id == case_id))
        if current is not None and row_version < current:  # it was visible when the user opened it
            raise ConflictError(None)
        raise AccessDenied("this case does not exist or is assigned to someone else")
    if case.row_version != row_version:
        raise ConflictError(case_view(ctx, case))
    return case


def _change(ctx: Context, case: Case, **values: object) -> None:
    """Change the case only if nobody else did. The WHERE clause also protects databases without a write lock."""
    changed = ctx.session.execute(
        sa.update(Case)
        .where(Case.id == case.id, Case.row_version == case.row_version)
        .values(row_version=case.row_version + 1, updated_at=utc_now(), **values)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        raise ConflictError(None)
    ctx.session.refresh(case)


@service(INVESTIGATOR, writes=True)
def take_case(ctx: Context, case_id: int, row_version: int) -> CaseView:
    """An investigator takes an unassigned case."""
    case = _open_for_change(ctx, case_id, row_version)
    if case.status != "new":
        raise NotAllowed("only a new case can be taken")
    _change(ctx, case, status="in_review", assignee_id=ctx.user.id)
    ctx.audit("take_case", "cases", case.id)
    return case_view(ctx, case)


@service(INVESTIGATOR, writes=True)
def resume_case(ctx: Context, case_id: int, row_version: int) -> CaseView:
    """The assigned investigator works again on a case the supervisor returned."""
    case = _open_for_change(ctx, case_id, row_version)
    if case.status != "returned":
        raise NotAllowed("only a returned case can be reviewed again")
    _change(ctx, case, status="in_review")
    ctx.audit("resume_case", "cases", case.id)
    return case_view(ctx, case)


@service(SUPERVISOR, writes=True)
def assign_case(ctx: Context, case_id: int, row_version: int, username: str) -> CaseView:
    """A supervisor gives a new or returned case, or one in review, to an investigator."""
    case = _open_for_change(ctx, case_id, row_version)
    if case.status not in ASSIGNABLE:
        raise NotAllowed("only a new or returned case, or one in review, can be assigned")
    person = ctx.session.scalar(sa.select(User).filter_by(username=username, role=INVESTIGATOR, active=True))
    if person is None:
        raise NotAllowed("cases can only be assigned to an active investigator")
    _change(ctx, case, status="in_review", assignee_id=person.id)
    ctx.audit("assign_case", "cases", case.id, assignee_id=person.id, assignee=person.username)
    return case_view(ctx, case)


@service(SUPERVISOR)
def list_investigators(ctx: Context) -> list[str]:
    query = sa.select(User.username).filter_by(role=INVESTIGATOR, active=True).order_by(User.username)
    return list(ctx.session.scalars(query))


def _check_reason(reason_code: str, note: str, to_status: str) -> str:
    if reason_code not in REASONS:
        raise NotAllowed(f"unknown reason code; use one of {', '.join(REASONS)}")
    note = note.strip()
    if len(note) > MAX_NOTE:
        raise NotAllowed(f"the note is longer than {MAX_NOTE} characters")
    if to_status in NOTE_REQUIRED and not note:
        raise NotAllowed(f"a note is required for: {STATUS_LABELS[to_status]}")
    return note


@service(INVESTIGATOR, SUPERVISOR, writes=True)
def decide(
    ctx: Context,
    case_id: int,
    row_version: int,
    to_status: str,
    reason_code: str,
    explanation_id: int,
    note: str = "",
    transcript_id: int | None = None,
) -> CaseView:
    """Clear or escalate (investigator, own case), or confirm or return an escalated case (supervisor).

    `explanation_id` is the explanation on the user's screen. It is saved with the decision and fixes the model
    version; the policy version is the one that put the case in the queue.
    """
    case = _open_for_change(ctx, case_id, row_version)
    if DECISIONS.get((case.status, to_status)) != ctx.user.role:
        raise NotAllowed(f"a {ctx.user.role} cannot change '{case.status}' to '{to_status}'")
    note = _check_reason(reason_code, note, to_status)
    explanation = ctx.session.get(Explanation, explanation_id)
    if explanation is None or explanation.transaction_id != case.transaction_id:
        raise NotAllowed("this explanation does not belong to the case")
    if transcript_id is not None:
        transcript = ctx.session.get(AssistantTranscript, transcript_id)
        if transcript is None or transcript.case_id != case.id:
            raise NotAllowed("this assistant transcript does not belong to the case")
    decision = Decision(
        case_id=case.id,
        author_id=ctx.user.id,
        from_status=case.status,
        to_status=to_status,
        reason_code=reason_code,
        note=note,
        model_version_id=explanation.model_version_id,
        policy_id=case.policy_id,
        explanation_id=explanation.id,
        transcript_id=transcript_id,
    )
    _change(ctx, case, status=to_status)
    return _save(ctx, case, decision, "decide")


@service(INVESTIGATOR, SUPERVISOR, writes=True)
def correct_decision(ctx: Context, decision_id: int, row_version: int, reason_code: str, note: str) -> CaseView:
    """Correct the reason or note of one's own decision. The old row stays; the new row points to it.

    The status cannot be corrected, because that would be a change outside the workflow.
    """
    old = ctx.session.get(Decision, decision_id)
    if old is None or old.author_id != ctx.user.id:
        raise AccessDenied("only the author can correct a decision")
    visible_case(ctx, old.case_id)
    case = _open_for_change(ctx, old.case_id, row_version)
    if ctx.session.scalar(sa.select(Decision.id).where(Decision.corrects_id == old.id)) is not None:
        raise NotAllowed("this entry was already corrected; correct the newest one")
    note = _check_reason(reason_code, note, old.to_status)
    same = ("case_id", "from_status", "to_status", "model_version_id", "policy_id", "explanation_id", "transcript_id")
    decision = Decision(
        author_id=ctx.user.id,
        reason_code=reason_code,
        note=note,
        corrects_id=old.id,
        **{name: getattr(old, name) for name in same},
    )
    _change(ctx, case)
    return _save(ctx, case, decision, "correct_decision")


def _save(ctx: Context, case: Case, decision: Decision, action: str) -> CaseView:
    ctx.session.add(decision)
    ctx.session.flush()
    ctx.audit(
        action,
        "cases",
        case.id,
        decision_id=decision.id,
        to_status=decision.to_status,
        model_version_id=decision.model_version_id,
        policy_id=decision.policy_id,
        explanation_id=decision.explanation_id,
    )
    return case_view(ctx, case)
