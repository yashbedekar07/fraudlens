"""Review queue: ranked cases with filters."""

import pandas as pd
import streamlit as st

from fraudlens.ingest.validation import TYPES
from fraudlens.services.access import AccessDenied, may
from fraudlens.services.cases import get_case, list_queue
from fraudlens.services.decisions import STATUS_LABELS, ConflictError, NotAllowed, take_case
from fraudlens.services.models import list_policies
from fraudlens.ui import common

PER_PAGE = 50
KEEP = {"persist_state": "session"}  # filters stay when the user opens a case and comes back

app, user = common.open_app(), common.actor()
reviews_cases = may(user, take_case)


def assign_to_me(case_id: int, row_version: int) -> None:
    try:
        take_case(app, user, case_id, row_version)
    except (ConflictError, NotAllowed, AccessDenied) as error:
        common.flash("error", str(error))
    except Exception:
        common.flash("error", common.report_unexpected("take_case"))
    else:
        st.session_state["case_id"] = case_id
        common.flash("success", f"Case {case_id} is now assigned to you. Open the Case page to review it.")


policies = list_policies(app, user)
if not policies:
    st.info("There is no review policy yet, so there is no queue.")
    st.stop()
active = policies[0]
st.caption(
    f"Ranked by {common.model_label(active.model_name, active.model_version)}, policy version {active.version}, "
    f"up to {active.reviews_per_day} reviews per day."
)

# ----------------------------------------------------------------------------- filters
statuses = st.pills(
    "Status",
    list(STATUS_LABELS),
    selection_mode="multi",
    default=["new", "in_review"] if reviews_cases else [],
    format_func=STATUS_LABELS.get,
    key="queue_status",
    help="No selection shows every status.",
    **KEEP,
)
types = st.pills("Transaction type", TYPES, selection_mode="multi", key="queue_type", **KEEP)
only_mine = reviews_cases and st.toggle("Only my cases", key="queue_mine", **KEEP)

with st.expander("More filters: amount, risk estimate, time and model"):
    left, right = st.columns(2)
    low = left.number_input("Amount from", min_value=0.0, value=None, key="queue_amount_from", **KEEP)
    high = right.number_input("Amount to", min_value=0.0, value=None, key="queue_amount_to", **KEEP)
    risk = {"min_value": 0.0, "max_value": 100.0, "value": None, **KEEP}
    risk_low = left.number_input("Simulated risk estimate from (%)", key="queue_risk_from", **risk)
    risk_high = right.number_input("Simulated risk estimate to (%)", key="queue_risk_to", **risk)
    day = {"min_value": 1, "value": None, "step": 1, **KEEP}
    day_low = left.number_input("From day", key="queue_day_from", **day)
    day_high = right.number_input("To day", key="queue_day_to", **day)
    models = {p.model_version_id: common.model_label(p.model_name, p.model_version) for p in policies}
    opened_by = st.multiselect(
        "Opened by model",
        list(models),
        format_func=models.get,
        key="queue_model",
        help="The model whose policy put the case in the queue.",
        **KEEP,
    )

ranges = ((low, high, "Amount"), (risk_low, risk_high, "Risk estimate"), (day_low, day_high, "Day"))
for first, last, name in ranges:
    if first is not None and last is not None and first > last:
        st.warning(f"{name}: 'from' is larger than 'to', so nothing can match.")
filters = {
    "statuses": statuses,
    "types": types,
    "only_mine": only_mine,
    "amounts": (low, high),
    "estimates": tuple(None if v is None else v / 100 for v in (risk_low, risk_high)),
    "steps": (None if day_low is None else (day_low - 1) * 24 + 1, None if day_high is None else day_high * 24),
    "opened_by": opened_by,
}

# ----------------------------------------------------------------------------- table
total = list_queue(app, user, limit=1, **filters).total
last_page = max(1, -(-total // PER_PAGE))
if st.session_state.get("queue_page", 1) > last_page:
    st.session_state["queue_page"] = last_page
table_area = st.container()  # filled below, so the page number can stand under the table
with st.container(horizontal=True, vertical_alignment="bottom"):
    number = st.number_input(f"Page (of {last_page})", 1, last_page, 1, key="queue_page", width=160)
    st.markdown(f"**{total:,}** matching cases")
cases = list_queue(app, user, limit=PER_PAGE, offset=(number - 1) * PER_PAGE, **filters).cases

if not cases:
    if list_queue(app, user, limit=1).total:
        table_area.info("No case matches these filters. Remove a filter to see more cases.")
    else:
        table_area.info("There are no cases for you yet. New cases appear here after a file is imported.")
else:
    table = pd.DataFrame(
        {
            "Rank": range((number - 1) * PER_PAGE + 1, (number - 1) * PER_PAGE + 1 + len(cases)),
            "Case": [c.case_id for c in cases],
            "Status": [STATUS_LABELS[c.status] for c in cases],
            "Simulated risk estimate": [
                None if c.simulated_risk_estimate is None else 100 * c.simulated_risk_estimate for c in cases
            ],
            "Type": [c.type for c in cases],
            "Amount": [c.amount for c in cases],
            "Time": [common.when(c.step) for c in cases],
            "Assigned to": [c.assignee or "" for c in cases],
        }
    )
    table_area.caption("Rank is within the filtered list. Select a row to open or take the case.")
    picked = table_area.dataframe(
        table,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        # A new key for each list, so a selection never moves to another case when the list changes.
        key=f"queue_table_{hash(tuple(c.case_id for c in cases))}",
        column_config={
            "Case": st.column_config.NumberColumn(format="%d"),
            "Simulated risk estimate": st.column_config.NumberColumn(format="%.2f%%"),
            "Amount": st.column_config.NumberColumn(format="localized"),
        },
        alt="Cases in review order, highest score first",
    ).selection.rows
    if picked and picked[0] < len(cases):
        case = cases[picked[0]]
        with table_area.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"Selected: **case {case.case_id}**")
            if st.button("Open case", type="primary", key="queue_open"):
                st.session_state["case_id"] = case.case_id
                st.switch_page(common.CASE_PAGE)
            if reviews_cases and case.status == "new":
                st.button(
                    "Assign to me", key="queue_take", on_click=assign_to_me, args=(case.case_id, case.row_version)
                )

# ----------------------------------------------------------------------------- search
st.subheader("Find a case")
with st.form("search", width=420):
    wanted = st.number_input("Case ID", min_value=1, value=None, step=1, key="search_id")
    if st.form_submit_button("Find case", key="search_submit") and wanted is not None:
        try:
            get_case(app, user, wanted)
        except AccessDenied:
            st.error("This case does not exist or is assigned to someone else.")
        else:
            st.session_state["case_id"] = wanted
            st.switch_page(common.CASE_PAGE)
