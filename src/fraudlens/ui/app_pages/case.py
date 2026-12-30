"""One case: transaction, saved model signals, decisions and history."""

import pandas as pd
import streamlit as st

from fraudlens.services.access import INVESTIGATOR, SUPERVISOR, AccessDenied
from fraudlens.services.cases import CaseView, get_case, get_destination_history
from fraudlens.services.decisions import (
    ASSIGNABLE,
    DECISIONS,
    MAX_NOTE,
    NOTE_REQUIRED,
    REASONS,
    STATUS_LABELS,
    ConflictError,
    NotAllowed,
    assign_case,
    correct_decision,
    decide,
    list_investigators,
    resume_case,
    take_case,
)
from fraudlens.ui import common

ACTIONS = {
    "cleared": "Clear",
    "escalated": "Escalate",
    "confirmed_suspicious": "Confirm as suspicious (simulated)",
    "returned": "Return",
}

app, user = common.open_app(), common.actor()


def save(done: str, function, *args, note: str = "") -> None:
    """Run a change. The arguments come from the screen the user saw, so a newer change by someone else is found."""
    try:
        function(app, user, *args)
    except ConflictError as error:
        common.flash("error", f"{error} The page now shows the latest state.", note)
    except (NotAllowed, AccessDenied) as error:
        common.flash("error", f"Not saved: {error}.", note)
    else:
        common.flash("success", done)


def save_decision(case_id: int, row_version: int, explanation_id: int, form: str) -> None:
    to_status = st.session_state.get(f"{form}_to")
    reason, note = st.session_state.get(f"{form}_reason"), st.session_state.get(f"{form}_note") or ""
    if to_status is None or reason is None:
        common.flash("error", "Not saved: choose a decision and a reason.", note)
        return
    done = f"Saved. Case {case_id} is now: {STATUS_LABELS.get(to_status, to_status)}."
    save(done, decide, case_id, row_version, to_status, reason, explanation_id, note, note=note)


def save_correction(decision_id: int, row_version: int, form: str) -> None:
    reason, note = st.session_state.get(f"{form}_reason"), st.session_state.get(f"{form}_note") or ""
    save("Correction saved. The old entry stays.", correct_decision, decision_id, row_version, reason, note, note=note)


def save_assignment(case_id: int, row_version: int, form: str) -> None:
    name = st.session_state.get(f"{form}_person")
    save(f"Case {case_id} is assigned to {name}.", assign_case, case_id, row_version, name)


def reason_and_note(form: str, reason: str | None = None, note: str = "") -> None:
    st.selectbox(
        "Reason",
        list(REASONS),
        index=list(REASONS).index(reason) if reason else None,
        format_func=REASONS.get,
        key=f"{form}_reason",
        placeholder="Choose a reason",
    )
    st.text_area(
        "Note",
        value=note,
        max_chars=MAX_NOTE,
        key=f"{form}_note",
        help="Describe the transaction, not the person.",
    )


# ----------------------------------------------------------------------------- the case
case_id = st.session_state.get("case_id")
if case_id is None:
    common.show_flash()
    st.info("No case is open. Choose one in the review queue.")
    st.stop()
try:
    case: CaseView = get_case(app, user, case_id)
    earlier = get_destination_history(app, user, case_id)
except AccessDenied:
    del st.session_state["case_id"]
    common.show_flash()
    st.error(f"Case {case_id} does not exist or is assigned to someone else.")
    st.stop()

model = next(m for m in case.models if m.model_version_id == case.queue_model_version_id)
with st.container(horizontal=True):
    st.metric("Status", STATUS_LABELS[case.status], border=True)
    st.metric("Assigned to", case.assignee or "Nobody", border=True)
    if model.simulated_risk_estimate is not None:
        st.metric("Simulated risk estimate", f"{model.simulated_risk_estimate:.2%}", border=True)

left, right = st.columns(2, gap="large")
with left:
    st.subheader("Transaction")
    facts = {
        "Type": case.type,
        "Amount": common.money(case.amount),
        "Time": common.when(case.step),
        "Sender balance before": common.money(case.old_balance_org),
        "Recipient balance before": common.money(case.old_balance_dest),
        "Sender (pseudonym)": case.origin,
        "Recipient (pseudonym)": case.destination,
    }
    st.table(
        pd.DataFrame({"Field": list(facts), "Value": list(facts.values())}),
        hide_index=True,
        hide_header=True,
        alt="Details of the transaction, as known before it was made",
    )

with right:
    st.subheader("Recipient before this transaction")
    if earlier.first_seen_step is None:
        st.markdown("Not seen in any earlier step.")
    else:
        st.markdown(
            f"First seen: {common.when(earlier.first_seen_step)}. "
            f"Earlier transactions saved in this app: {earlier.total:,}."
        )
    if earlier.latest:
        st.dataframe(
            pd.DataFrame(
                {
                    "Time": [common.when(t.step) for t in earlier.latest],
                    "Type": [t.type for t in earlier.latest],
                    "Amount": [t.amount for t in earlier.latest],
                }
            ),
            hide_index=True,
            column_config={"Amount": st.column_config.NumberColumn(format="localized")},
            alt="Latest earlier transactions to the same recipient, newest first",
        )

st.subheader("Why the model ranked it")
st.caption(
    f"{common.model_label(model.name, model.version)}, version {model.version}. Saved when the file was imported. "
    "A positive contribution raises the score, a negative one lowers it."
)
st.dataframe(
    pd.DataFrame(
        {
            "Signal": [i.feature for i in model.items],
            "Value": [common.plain(i.value) for i in model.items],
            "Contribution": [i.contribution for i in model.items],
            "Source": [i.source for i in model.items],
        }
    ),
    hide_index=True,
    column_config={"Contribution": st.column_config.NumberColumn(format="%+.3f")},
    alt="Signals of the model, largest contribution first",
)

# ----------------------------------------------------------------------------- decisions
# The version is part of every key, so a changed case always gets an empty form.
form = f"case_{case.case_id}_{case.row_version}"
left, right = st.columns(2, gap="large")
with left:
    st.subheader("Decision")
    common.show_flash()
    options = [to for (start, to), role in DECISIONS.items() if start == case.status and role == user.role]
    if user.role == INVESTIGATOR and case.status == "new":
        st.markdown("Nobody is working on this case.")
        st.button(
            "Assign to me",
            type="primary",
            key="case_take",
            on_click=save,
            args=(f"Case {case.case_id} is now assigned to you.", take_case, case.case_id, case.row_version),
        )
    elif user.role == INVESTIGATOR and case.status == "returned":
        st.markdown("The supervisor returned this case. The reason is in the history.")
        st.button(
            "Review again",
            type="primary",
            key="case_resume",
            on_click=save,
            args=(f"Case {case.case_id} is in review again.", resume_case, case.case_id, case.row_version),
        )
    elif options:
        with st.form(f"{form}_decide"):
            st.segmented_control("Decision", options, format_func=ACTIONS.get, key=f"{form}_to")
            reason_and_note(form)
            needs_note = [ACTIONS[o] for o in options if o in NOTE_REQUIRED]
            st.caption(f"A note is required for: {', '.join(needs_note)}.")
            st.form_submit_button(
                "Save decision",
                type="primary",
                key="case_decide",
                on_click=save_decision,
                args=(case.case_id, case.row_version, model.explanation_id, form),
            )
    else:
        st.markdown("There is nothing for you to decide in this status.")

    if user.role == SUPERVISOR and case.status in ASSIGNABLE:
        with st.form(f"{form}_assign"):
            people = [name for name in list_investigators(app, user) if name != case.assignee]
            st.selectbox("Investigator", people, key=f"{form}_person")
            st.form_submit_button(
                "Assign case", key="case_assign", on_click=save_assignment, args=(case.case_id, case.row_version, form)
            )

    replaced = {h.corrects_id for h in case.history}
    mine = [h for h in case.history if h.author == user.username and h.decision_id and h.decision_id not in replaced]
    if mine and user.role in (INVESTIGATOR, SUPERVISOR):
        with st.expander("Correct my last entry"), st.form(f"{form}_correct"):
            st.caption("You can change the reason and the note, not the decision. The old entry stays visible.")
            reason_and_note(f"{form}_fix", mine[-1].reason_code, mine[-1].note)
            st.form_submit_button(
                "Save correction",
                key="case_correct",
                on_click=save_correction,
                args=(mine[-1].decision_id, case.row_version, f"{form}_fix"),
            )

with right:
    st.subheader("History")
    if not case.history:
        st.markdown("Nothing has happened yet.")
    for entry in case.history:
        with st.container(border=True):
            if entry.action == "correct_decision":
                title = f"Correction by {entry.author}"
            elif entry.action == "decide":
                title = f"{STATUS_LABELS[entry.to_status]} by {entry.author}"
            elif entry.action == "assign_case":
                title = f"Assigned to {entry.assignee} by {entry.author}"
            elif entry.action == "resume_case":
                title = f"Review continued by {entry.author}"
            else:
                title = f"Taken by {entry.author}"
            old = " (corrected later)" if entry.decision_id in replaced and entry.decision_id else ""
            st.markdown(f"**{title}**{old}")
            if entry.reason_code:
                st.markdown(f"Reason: {REASONS[entry.reason_code]}")
            if entry.note:
                st.text(entry.note)  # plain text: a note can never add links or images to the page
            details = f"{entry.at:%Y-%m-%d %H:%M} UTC"
            if entry.model:
                details += f" · {entry.model} · policy version {entry.policy_version}"
            st.caption(details)
