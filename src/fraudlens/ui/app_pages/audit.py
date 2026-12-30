"""Audit log. Read only; the database itself refuses changes."""

import json

import pandas as pd
import streamlit as st

from fraudlens.services.models import list_audit_log
from fraudlens.ui import common

app, user = common.open_app(), common.actor()

limit = st.selectbox("Newest entries", [200, 500, 1000], key="audit_limit", width=200)
entries = list_audit_log(app, user, limit=limit)
people = sorted({e.username for e in entries if e.username})
actions = sorted({e.action for e in entries})
left, right = st.columns(2)
who = left.multiselect("User", people, key="audit_user")
what = right.multiselect("Action", actions, key="audit_action")
entries = [e for e in entries if (not who or e.username in who) and (not what or e.action in what)]
st.caption(f"{len(entries):,} entries, newest first. An action that ends in .failed was refused; nothing was changed.")
st.dataframe(
    pd.DataFrame(
        {
            "Entry": [e.id for e in entries],
            "At (UTC)": [f"{e.at:%Y-%m-%d %H:%M:%S}" for e in entries],
            "User": [e.username or "unknown" for e in entries],
            "Action": [e.action for e in entries],
            "Object": [f"{e.entity} {e.entity_id}" if e.entity else "" for e in entries],
            "Details": [json.dumps(e.details) if e.details else "" for e in entries],
        }
    ),
    hide_index=True,
    alt="Audit log entries, newest first",
)
