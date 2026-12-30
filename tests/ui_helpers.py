"""Helpers for the screen tests."""

from __future__ import annotations

from conftest import ROOT
from streamlit.testing.v1 import AppTest

from fraudlens.services.cases import get_case, list_queue
from fraudlens.ui.common import UNEXPECTED

APP = str(ROOT / "src" / "fraudlens" / "ui" / "app.py")
QUEUE, CASE = "app_pages/queue.py", "app_pages/case.py"


def ok(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
    assert UNEXPECTED not in [e.value for e in at.error]
    assert "not an allegation" in at.warning[0].value  # the banner, on every page
    return at


def log_in(at, username, password):
    at.text_input(key="login_username").set_value(username)
    at.text_input(key="login_password").set_value(password)
    at.button(key="login_submit").click().run()


def open_case(at, case_id):
    at.number_input(key="search_id").set_value(case_id)
    return ok(at.button(key="search_submit").click().run())


def texts(at) -> str:
    kinds = (at.title, at.markdown, at.caption, at.text, at.error, at.success, at.info, at.code)
    return "\n".join(str(e.value) for kind in kinds for e in kind)


def metric(at, label):
    return next(m.value for m in at.metric if m.label == label)


def fill(at, case, to, reason="insufficient_evidence", note="a note"):
    form = f"case_{case.case_id}_{case.row_version}"
    at.segmented_control(key=f"{form}_to").set_value(to)
    at.selectbox(key=f"{form}_reason").set_value(reason)
    at.text_area(key=f"{form}_note").set_value(note)
    return at


def top(app, actor, **filters):
    return get_case(app, actor, list_queue(app, actor, **filters).cases[0].case_id)


def shown(case):
    return next(m.explanation_id for m in case.models if m.model_version_id == case.queue_model_version_id)
