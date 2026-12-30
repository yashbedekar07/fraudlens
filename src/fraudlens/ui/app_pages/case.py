"""One case: transaction, saved model signals, decisions and history."""

import altair as alt
import pandas as pd
import streamlit as st

from fraudlens import evidence
from fraudlens.llm.assistant import ask
from fraudlens.llm.guard import CITATION
from fraudlens.llm.providers import provider_from
from fraudlens.services.access import AccessDenied
from fraudlens.services.assistant import MAX_QUESTION, list_transcripts
from fraudlens.services.cases import CaseView, ModelView, get_case, get_destination_history, get_queue_ranks
from fraudlens.services.decisions import (
    MAX_NOTE,
    NOTE_REQUIRED,
    REASONS,
    STATUS_LABELS,
    ConflictError,
    NotAllowed,
    assign_case,
    available_actions,
    correct_decision,
    decide,
    list_investigators,
    resume_case,
    take_case,
)
from fraudlens.settings import load_settings
from fraudlens.ui import common

ACTIONS = {
    "cleared": "Clear",
    "escalated": "Escalate",
    "confirmed_suspicious": "Confirm as suspicious (simulated)",
    "returned": "Return",
}

QUESTIONS = {
    "Why was this ranked for review?": "case_ask_why",
    "What speaks for an innocent explanation?": "case_ask_innocent",
}
FALLBACKS = {
    "off": "No AI model is running, so this is the fixed summary. You can continue as usual.",
    "timeout": "The AI model took too long, so this is the fixed summary. You can continue as usual.",
    "limit": "The limit of the free AI plan is reached, so this is the fixed summary. You can continue as usual.",
    "error": "The AI model did not work, so this is the fixed summary. You can continue as usual.",
    "blocked": "The answer of the AI model failed a safety check and is not shown. This is the fixed summary.",
    "declined": "The assistant does not answer questions about guilt or about what to decide.",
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
    except Exception:
        common.flash("error", common.report_unexpected(function.__name__), note)
    else:
        common.flash("success", done)


def save_decision(case_id: int, row_version: int, explanation_id: int, form: str, transcript_id: int | None) -> None:
    to_status = st.session_state.get(f"{form}_to")
    reason, note = st.session_state.get(f"{form}_reason"), st.session_state.get(f"{form}_note") or ""
    if to_status is None or reason is None:
        common.flash("error", "Not saved: choose a decision and a reason.", note)
        return
    done = f"Saved. Case {case_id} is now: {STATUS_LABELS.get(to_status, to_status)}."
    save(done, decide, case_id, row_version, to_status, reason, explanation_id, note, transcript_id, note=note)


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


def contribution_bars(shown: ModelView) -> alt.LayerChart:
    """Bars to the right raise the score, bars to the left lower it, and the number has a sign.

    So nothing depends on the colour alone. Red and blue also stay apart for colour-blind people.
    """
    data = pd.DataFrame(
        {
            "Signal": [f"{evidence.feature_label(i.feature)}: {evidence.value_text(i)}" for i in shown.items],
            "Contribution": [i.contribution for i in shown.items],
            "Number": [f"{i.contribution:+.3f}" for i in shown.items],
            "Effect": ["raises the score" if i.contribution >= 0 else "lowers the score" for i in shown.items],
        }
    )
    colours = alt.Scale(domain=["raises the score", "lowers the score"], range=["#e34948", "#2a78d6"])
    base = alt.Chart(data).encode(
        x=alt.X("Contribution:Q", title="Contribution to the raw score", scale=alt.Scale(padding=50)),
        y=alt.Y("Signal:N", sort=None, title=None, axis=alt.Axis(labelLimit=300)),
        tooltip=["Signal", "Number", "Effect"],
    )
    bars = base.mark_bar(size=16, cornerRadiusEnd=4).encode(
        color=alt.Color("Effect:N", scale=colours, legend=alt.Legend(orient="top", title=None))
    )
    right = base.mark_text(align="left", dx=5).encode(text="Number").transform_filter("datum.Contribution >= 0")
    left = base.mark_text(align="right", dx=-5).encode(text="Number").transform_filter("datum.Contribution < 0")
    return (bars + right + left).properties(height=alt.Step(28))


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

actions = available_actions(user, case)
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
signals, compare, assistant = st.tabs(["Evidence", "Compare models", "Assistant"])
with signals:
    st.markdown(evidence.summary(model))
    st.altair_chart(contribution_bars(model), alt=f"Contribution of each signal. {evidence.summary(model)}")
    st.dataframe(
        pd.DataFrame(
            {
                "Signal": [evidence.feature_label(i.feature) for i in model.items],
                "Value": [evidence.value_text(i) for i in model.items],
                "Contribution": [i.contribution for i in model.items],
                "Where the value comes from": [i.source for i in model.items],
            }
        ),
        hide_index=True,
        column_config={"Contribution": st.column_config.NumberColumn(format="%+.3f")},
        alt="Signals of the model with value, contribution and source, largest contribution first",
    )
    reasons = evidence.innocent_reasons(model)
    if reasons:
        st.info("**Common legitimate reasons for this pattern**\n\n" + "\n".join(f"- {r}" for r in reasons))
    st.caption(
        f"{common.model_label(model.name, model.version)}, version {model.version}. Calibration of the simulated risk "
        f"estimate: {evidence.calibration_label(model.calibration)}. All values "
        f"were saved when the file was imported and are not calculated again."
    )

with compare:
    own_set = next(key for key, names in evidence.COMPARISONS.items() if model.name in names)
    chosen = st.segmented_control(
        "Signals the models may use",
        list(evidence.COMPARISONS),
        default=own_set,
        required=True,
        format_func=evidence.COMPARISON_LABELS.get,
        key=f"case_{case.case_id}_compare",
        help="The balance signal shows directly that a transaction empties the account. In this simulated data almost "
        "every fraud does that, so models that see it look better than they would on real data.",
    )
    by_name = {m.name: m for m in case.models}  # ordered by version, so the newest version of a model wins
    by_name[model.name] = model
    shown = [by_name[name] for name in evidence.COMPARISONS[chosen] if name in by_name]
    ranks = get_queue_ranks(app, user, case.case_id)
    st.dataframe(
        pd.DataFrame(
            {
                "Model": [common.model_label(m.name, m.version) for m in shown],
                "Simulated risk estimate": [
                    "none (rule)" if m.simulated_risk_estimate is None else f"{m.simulated_risk_estimate:.2%}"
                    for m in shown
                ],
                "Queue rank": [ranks.by_model[m.model_version_id] for m in shown],
                "Raw score": [m.raw_score for m in shown],
                "Ranks the queue": ["yes" if m is model else "no" for m in shown],
                "Version": [m.version for m in shown],
            }
        ),
        hide_index=True,
        column_config={"Raw score": st.column_config.NumberColumn(format="%.3f")},
        alt="Queue rank, estimate and raw score of each model for this transaction",
    )
    st.info(
        "**Raw scores of different models cannot be compared:** every model has its own scale. Compare the queue rank. "
        f"It is the place this case would have among all {ranks.total:,} cases if that model ordered the queue."
    )
    names = list(dict.fromkeys(i.feature for m in shown for i in m.items))
    parts = {evidence.model_label(m.name): {i.feature: i.contribution for i in m.items} for m in shown}
    st.markdown("**Contribution of each signal**")
    st.dataframe(
        pd.DataFrame(
            {
                "Signal": [evidence.feature_label(n) for n in names],
                **{label: [part.get(n) for n in names] for label, part in parts.items()},
            }
        ),
        hide_index=True,
        column_config={label: st.column_config.NumberColumn(format="%+.3f") for label in parts},
        placeholder="not used",
        alt="Contribution of each signal in each model",
    )
    st.caption(
        "Compare the signs and the order inside one column, not the numbers between columns: every model has its own "
        "scale. Different answers are normal and are a reason to look closer."
    )
    for m in shown:
        st.markdown(f"- {evidence.summary(m)}")

with assistant:
    transcript_id = None
    if actions.ask:
        st.caption(
            "The assistant reads the saved evidence of this case. It cannot change anything and does not decide. "
            "Its answers can be wrong: check them against the Evidence tab."
        )
        question = None
        with st.container(horizontal=True):
            for text, key in QUESTIONS.items():
                if st.button(text, key=key):
                    question = text
        with st.form("case_ask", clear_on_submit=True):
            typed = st.text_input("Your question about this case", max_chars=MAX_QUESTION, key="case_question")
            if st.form_submit_button("Ask", key="case_ask_submit") and typed.strip():
                question = typed
        if question:
            settings = load_settings()
            try:
                provider = provider_from(settings)
            except ValueError as error:
                provider = None
                st.warning(f"Wrong assistant settings: {error}.")
            with st.spinner("Reading the evidence"):
                ask(app, user, case.case_id, question, provider, settings.llm_timeout_s)
    transcripts = list_transcripts(app, user, case.case_id)
    if not transcripts:
        st.markdown("No questions have been asked about this case.")
    for entry in reversed(transcripts):
        with st.container(border=True):
            st.markdown(f"**Question by {entry.author}**")
            st.text(entry.question)
            if entry.fallback:
                st.warning(FALLBACKS[entry.fallback.partition(":")[0]])
            st.text(CITATION.sub(lambda m: f"[{evidence.feature_label(m[1])}]", entry.answer))  # never as Markdown
            writer = f"Written by {entry.llm}" if entry.source == "model" else "Fixed text, not written by an AI model"
            st.caption(f"{writer} · {entry.created_at:%Y-%m-%d %H:%M} UTC · evidence {entry.evidence_sha256[:12]}")
    if transcripts:
        transcript_id = transcripts[-1].transcript_id  # the newest one on the screen is saved with the decision

# ----------------------------------------------------------------------------- decisions
# The version is part of every key, so a changed case always gets an empty form.
form = f"case_{case.case_id}_{case.row_version}"
left, right = st.columns(2, gap="large")
with left:
    st.subheader("Decision")
    common.show_flash()
    if actions.take:
        st.markdown("Nobody is working on this case.")
        st.button(
            "Assign to me",
            type="primary",
            key="case_take",
            on_click=save,
            args=(f"Case {case.case_id} is now assigned to you.", take_case, case.case_id, case.row_version),
        )
    elif actions.resume:
        st.markdown("The supervisor returned this case. The reason is in the history.")
        st.button(
            "Review again",
            type="primary",
            key="case_resume",
            on_click=save,
            args=(f"Case {case.case_id} is in review again.", resume_case, case.case_id, case.row_version),
        )
    elif actions.decide:
        with st.form(f"{form}_decide"):
            st.segmented_control("Decision", actions.decide, format_func=ACTIONS.get, key=f"{form}_to")
            reason_and_note(form)
            needs_note = [ACTIONS[o] for o in actions.decide if o in NOTE_REQUIRED]
            st.caption(f"A note is required for: {', '.join(needs_note)}.")
            st.form_submit_button(
                "Save decision",
                type="primary",
                key="case_decide",
                on_click=save_decision,
                args=(case.case_id, case.row_version, model.explanation_id, form, transcript_id),
            )
    else:
        st.markdown("There is nothing for you to decide in this status.")

    if actions.assign:
        with st.form(f"{form}_assign"):
            people = [name for name in list_investigators(app, user) if name != case.assignee]
            st.selectbox("Investigator", people, key=f"{form}_person")
            st.form_submit_button(
                "Assign case", key="case_assign", on_click=save_assignment, args=(case.case_id, case.row_version, form)
            )

    last = actions.correct
    if last:
        with st.expander("Correct my last entry"), st.form(f"{form}_correct"):
            st.caption("You can change the reason and the note, not the decision. The old entry stays visible.")
            reason_and_note(f"{form}_fix", last.reason_code, last.note)
            st.form_submit_button(
                "Save correction",
                key="case_correct",
                on_click=save_correction,
                args=(last.decision_id, case.row_version, f"{form}_fix"),
            )

replaced = {h.corrects_id for h in case.history}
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
