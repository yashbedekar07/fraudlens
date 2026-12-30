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
        st.error(
            "Login failed. The username or password is wrong, or there were too many attempts. After 5 wrong "
            "passwords an account has to wait 15 minutes."
        )
    else:
        st.rerun()

st.caption(
    "Ask the project team for a demo username and password."
    if common.is_online()
    else "The demo usernames and passwords are in `demo_users.txt` in the project folder of the computer that runs it."
)
