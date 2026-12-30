"""Start of the app: `make app`, or `streamlit run src/fraudlens/ui/app.py`."""

import streamlit as st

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
except common.NotReady as error:
    st.error(str(error))
    st.stop()

page.run()
