"""Start of the app: `make app`. It makes the app answer only on this computer. Online: online_app.py."""

import streamlit as st

from fraudlens.services.access import NotReady, may
from fraudlens.services.imports import list_imports
from fraudlens.services.models import list_audit_log, list_models
from fraudlens.ui import common


def log_out() -> None:
    st.session_state.clear()


st.set_page_config(layout="wide")

user = st.session_state.get("actor")
if user is None:
    pages = [st.Page("app_pages/login.py", title="Log in to FraudLens", icon=":material/login:")]
else:
    pages = [
        st.Page(
            common.QUEUE_PAGE,
            title="Review queue",
            icon=":material/list:",
            help="Cases ranked by the active model. Filter them, open one or assign it to yourself.",
        ),
        st.Page(
            common.CASE_PAGE,
            title="Case",
            icon=":material/search:",
            help="One transaction with its context, its history and the decisions you can make.",
        ),
    ]
    # Hiding a page is only for clarity. The services check the role again on every call.
    if may(user, list_imports) and may(user, list_models):
        pages += [
            st.Page(
                common.IMPORTS_PAGE,
                title="Imports",
                icon=":material/upload_file:",
                help="Imported files. The analyst checks and imports new files here.",
            ),
            st.Page(
                common.MODELS_PAGE,
                title="Models and policies",
                icon=":material/tune:",
                help="Which model versions are registered and which policy ranks the queue.",
            ),
        ]
    if may(user, list_audit_log):
        pages.append(
            st.Page(
                common.AUDIT_PAGE,
                title="Audit log",
                icon=":material/history:",
                help="Who did what and when. Entries cannot be changed.",
            )
        )
page = st.navigation(pages, position="hidden" if user is None else "sidebar")

if user is not None:
    with st.sidebar:
        st.caption(f"Logged in as **{user.username}** ({user.role})")
        st.button("Log out", key="log_out", icon=":material/logout:", on_click=log_out)

case_id = st.session_state.get("case_id")
st.title(f"Case {case_id}" if page.title == "Case" and case_id else page.title)
st.warning(common.BANNER, icon=":material/science:")
if page.title != "Case":  # the case page shows messages next to the decision, where the user is looking
    common.show_flash()

try:
    common.open_app()
except NotReady as error:
    st.error(str(error))
    st.stop()
if common.is_online():
    st.info(common.ONLINE_NOTICE, icon=":material/cloud:")

try:
    page.run()
except Exception:  # the last net: a user never sees a Python error
    st.error(common.report_unexpected(page.title))
