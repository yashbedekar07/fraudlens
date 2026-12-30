"""Login page."""

import streamlit as st

from fraudlens.services.access import LoginFailed, login
from fraudlens.ui import common

with st.form("login", width=420):
    username = st.text_input("Username", key="login_username", autocomplete="username")
    password = st.text_input("Password", type="password", key="login_password", autocomplete="current-password")
    submitted = st.form_submit_button("Log in", type="primary", key="login_submit")

if submitted:
    try:
        st.session_state["actor"] = login(common.open_app(), username.strip(), password)
    except LoginFailed:
        st.error("Wrong username or password.")
    else:
        st.rerun()

st.caption(
    "The demo usernames and passwords are in `demo_users.txt` in the project folder of the computer that runs it."
)
