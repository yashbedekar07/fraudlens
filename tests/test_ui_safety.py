"""What the screens must never show: labels, masked fields, Python errors. And what screen code must not contain."""

from __future__ import annotations

import functools
import logging
import re

import pytest
from conftest import ROOT, USERS, as_csv
from streamlit.testing.v1 import AppTest
from ui_helpers import APP, log_in, ok, open_case, shown, texts, top

from fraudlens.services.access import App
from fraudlens.services.decisions import decide, take_case
from fraudlens.ui.common import UNEXPECTED

PAGES = ["app_pages/queue.py", "app_pages/case.py", "app_pages/imports.py", "app_pages/models.py", "app_pages/audit.py"]
# Values that exist nowhere else, so finding one on a page proves a leak.
MASKED = {
    "isFraud": "LEAK-A",
    "isFlaggedFraud": "LEAK-B",
    "newbalanceOrig": "987654321.25",
    "newbalanceDest": "87654321.75",
}
NAMES = re.compile(r"is_?fraud|is_?flagged|new_?balance", re.IGNORECASE)


def everything(at) -> str:
    """All text and all tables of a page. A table's download button exports exactly the table."""
    tables = [d.value.to_csv() for d in [*at.dataframe, *at.table]]
    charts = [str(c.proto) for c in at.get("vega_lite_chart")]
    options = [str(getattr(w, "options", "")) for w in [*at.pills, *at.multiselect, *at.selectbox]]
    return "\n".join(
        [texts(at), *(w.value for w in at.warning), *(str(m.value) for m in at.metric)] + tables + charts + options
    )


def leaks(text: str) -> list[str]:
    plain = text.replace(",", "")
    return [v for v in MASKED.values() if v in plain or v.split(".")[0] in plain]


@pytest.fixture
def marked(app, passwords, batch, monkeypatch):
    """The app after importing, through the screen, a file whose masked columns hold values that can be recognised."""
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", str(app.db.url))
    monkeypatch.setattr(App, "from_settings", classmethod(lambda cls, settings: app))
    monkeypatch.setenv("LLM_PROVIDER", "none")
    file = batch.assign(**MASKED)

    def start(name):
        at = AppTest.from_file(APP, default_timeout=60).run()
        log_in(at, name, passwords[name])
        return ok(at)

    return start, file


def test_labels_and_masked_fields_are_on_no_screen(marked, app, actors, caplog):
    start, file = marked
    at = start("analyst")
    at.switch_page("app_pages/imports.py").run()
    pages = []
    bad = file.astype({"amount": object})
    bad.loc[bad.index[7], "amount"] = -5
    for name, content in (("bad.csv", bad), ("good.csv", file)):
        at.file_uploader[0].upload(name, as_csv(content)).run()
        at.button(key="import_check").click().run()
        pages.append(everything(ok(at)))
    at.button(key="import_save").click().run()
    pages.append(everything(ok(at)))
    assert "opened 100 cases" in at.success[0].value
    # The import page names the columns it drops, as it should. It never shows a value.
    assert all(NAMES.search(p) for p in pages) and not any(leaks(p) for p in pages)

    for name in USERS:
        at = open_case(start(name), top(app, actors[name]).case_id)
        for key in ("case_ask_why",):
            if key in [b.key for b in at.button]:
                at.button(key=key).click().run()
        for page in PAGES:
            if page == PAGES[1]:
                choice = next(w for w in at.segmented_control if w.key.endswith("_compare"))
                choice.set_value("with_drain").run()
            else:
                try:
                    at.switch_page(page).run()
                except ValueError:  # this role does not have the page
                    continue
            text = everything(ok(at))
            assert len(text) > 200 and not leaks(text), (name, page)
            if page != "app_pages/imports.py":
                assert not NAMES.search(text), (name, page, NAMES.search(text))
            at.switch_page(PAGES[1]).run()
    assert not leaks(caplog.text)


# ----------------------------------------------------------------------------- errors
def broken(*args, **kwargs):
    raise RuntimeError("secret detail in table users, column password_hash")


def test_an_unexpected_error_shows_a_plain_message(screen, full_app, actors, monkeypatch, caplog):
    at = screen("investigator1")
    monkeypatch.setattr("fraudlens.services.cases.list_queue", broken)
    logging.getLogger("fraudlens.ui").addHandler(caplog.handler)
    at.run()
    assert not at.exception and at.error[0].value == UNEXPECTED
    assert "secret detail" not in everything(at) and "RuntimeError" not in everything(at)
    logging.getLogger("fraudlens.ui").removeHandler(caplog.handler)
    assert "secret detail" in caplog.text  # the log has it, through the redacting formatter


def test_an_unexpected_error_while_saving_keeps_the_note(screen, full_app, actors, monkeypatch):
    case = top(full_app, actors["investigator1"])
    at = open_case(screen("investigator1"), case.case_id)
    monkeypatch.setattr("fraudlens.services.decisions.take_case", functools.wraps(take_case)(broken))
    at.run()
    at.button(key="case_take").click().run()
    assert not at.exception and UNEXPECTED in [e.value for e in at.error] and "secret detail" not in everything(at)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("LLM_TIMEOUT_S", "soon", "must be a number"),
        ("FRAUDLENS_ID_SECRET", "abc123", "secret key"),
    ],
)
def test_wrong_settings_are_explained(screen, monkeypatch, name, value, message):
    import streamlit as st

    screen()
    st.cache_resource.clear()
    monkeypatch.setenv(name, value)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception and message in at.error[0].value and value not in at.error[0].value
    st.cache_resource.clear()


def test_a_damaged_database_is_explained(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    path.write_bytes(b"this is not a database" * 100)
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    monkeypatch.setenv("FRAUDLENS_ID_SECRET", "x" * 40)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception and "cannot be read" in at.error[0].value


def test_an_empty_queue_says_why(app, passwords, screen, full_app, actors, monkeypatch):
    at = screen("supervisor")
    at.number_input(key="queue_amount_from").set_value(10.0**12).run()
    assert "Remove a filter" in ok(at).info[0].value
    monkeypatch.setattr(
        "fraudlens.services.cases.list_queue", lambda *a, **k: type("Q", (), {"total": 0, "cases": ()})()
    )
    assert "after a file is imported" in ok(at.run()).info[0].value


# ----------------------------------------------------------------------------- screen code
FORBIDDEN = {
    "SQL or database code": r"sqlalchemy|sqlite|\bsa\.|\.execute\(|\bselect\(|\bSELECT\b|\.db\b|db\.engine",
    "a decision based on a role": r"\brole\s*(==|!=|in\b|not in\b)|\b(INVESTIGATOR|SUPERVISOR|ANALYST|AUDITOR)\b",
}


@pytest.mark.parametrize("path", sorted((ROOT / "src/fraudlens/ui").rglob("*.py")), ids=lambda p: p.stem)
def test_screens_have_no_sql_and_no_permission_decisions(path):
    code = path.read_text(encoding="utf-8")
    for what, pattern in FORBIDDEN.items():
        found = re.search(pattern, code)
        assert found is None, f"{path.name} contains {what}: {found[0]!r}"


def test_a_case_of_someone_else_is_refused_by_the_service(screen, full_app, actors):
    case = top(full_app, actors["investigator2"])
    case = take_case(full_app, actors["investigator2"], case.case_id, case.row_version)
    decide(full_app, actors["investigator2"], case.case_id, case.row_version, "cleared", "new_destination", shown(case))
    at = screen("investigator1")
    at.session_state["case_id"] = case.case_id  # as if the screen had offered it by mistake
    at.switch_page("app_pages/case.py").run()
    assert "does not exist or is assigned" in ok(at).error[0].value and not at.metric
