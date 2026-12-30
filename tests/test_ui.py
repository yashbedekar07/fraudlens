"""Screens (P3.5) with Streamlit's AppTest: no browser, but the real pages, services and database."""

from __future__ import annotations

import secrets

import pytest
import sqlalchemy as sa
from conftest import ROOT, USERS, as_csv
from streamlit.testing.v1 import AppTest

from fraudlens import evidence
from fraudlens.db.schema import AuditEntry, Decision
from fraudlens.services import cases, decisions
from fraudlens.services.access import App
from fraudlens.services.cases import get_case, get_destination_history, list_queue
from fraudlens.services.decisions import assign_case, decide, take_case
from fraudlens.services.models import list_policies

APP = str(ROOT / "src" / "fraudlens" / "ui" / "app.py")
QUEUE, CASE = "app_pages/queue.py", "app_pages/case.py"


@pytest.fixture
def screen(full_app, passwords, monkeypatch):
    """`screen("investigator1")` gives a browser session of that user, on the queue page."""
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", str(full_app.db.url))
    monkeypatch.setenv("FRAUDLENS_ID_SECRET", secrets.token_urlsafe(48))

    def start(username: str | None = None, password: str | None = None) -> AppTest:
        at = AppTest.from_file(APP, default_timeout=30).run()
        if username:
            log_in(at, username, password or passwords[username])
        return ok(at)

    return start


def ok(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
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


# ----------------------------------------------------------------------------- login
def test_login(screen, passwords):
    at = screen()
    assert at.title[0].value == "Log in to FraudLens" and not at.dataframe
    log_in(at, "investigator1", "wrong password")
    first = ok(at).error[0].value
    log_in(at, "nobody", passwords["investigator1"])
    assert ok(at).error[0].value == first  # does not say which part was wrong
    log_in(at, "investigator1", passwords["investigator1"])
    assert ok(at).title[0].value == "Review queue"
    at.button(key="log_out").click().run()
    assert ok(at).title[0].value == "Log in to FraudLens" and "actor" not in at.session_state


def test_pages_cannot_be_opened_without_login(screen):
    at = screen()
    with pytest.raises(ValueError):  # the page does not exist before login
        at.switch_page(QUEUE).run()


def test_missing_database_is_explained_and_not_created(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", f"sqlite:///{(tmp_path / 'none.db').as_posix()}")
    at = ok(AppTest.from_file(APP, default_timeout=30).run())
    assert "make seed-demo" in at.error[0].value and not list(tmp_path.iterdir())


# ----------------------------------------------------------------------------- queue
@pytest.mark.parametrize("name", USERS)
def test_every_role_sees_its_queue_in_the_right_order(screen, full_app, actors, name):
    at = screen(name)
    chosen = at.pills(key="queue_status").value
    page = list_queue(full_app, actors[name], statuses=chosen, limit=50)
    assert at.dataframe[0].value["Case"].tolist() == [c.case_id for c in page.cases]
    assert f"**{page.total}** matching cases" in texts(at)
    at.number_input(key="queue_page").set_value(2).run()
    second = list_queue(full_app, actors[name], statuses=chosen, limit=50, offset=50)
    assert ok(at).dataframe[0].value["Case"].tolist() == [c.case_id for c in second.cases]
    assert at.dataframe[0].value["Rank"].iloc[0] == 51


def test_filters_on_the_screen(screen):
    at = screen("supervisor")
    at.pills(key="queue_type").set_value(["TRANSFER"])
    at.number_input(key="queue_amount_from").set_value(2000.0).run()
    table = ok(at).dataframe[0].value
    assert len(table) and set(table["Type"]) == {"TRANSFER"} and table["Amount"].min() >= 2000
    at.number_input(key="queue_amount_to").set_value(1.0).run()
    assert "nothing can match" in at.warning[1].value and not at.dataframe
    at.number_input(key="queue_amount_from").set_value(None)
    at.number_input(key="queue_amount_to").set_value(None).run()
    at.number_input(key="queue_day_from").set_value(27).run()
    assert all(t.startswith(("Day 27,", "Day 28,")) for t in ok(at).dataframe[0].value["Time"])


def test_filters_stay_after_opening_a_case(screen):
    at = screen("supervisor")
    at.pills(key="queue_type").set_value(["CASH_OUT"]).run()
    open_case(at, int(at.dataframe[0].value["Case"].iloc[0]))
    at.switch_page(QUEUE).run()
    assert ok(at).pills(key="queue_type").value == ["CASH_OUT"]


def test_service_filters_match_a_plain_check(full_app, actors):
    boss = actors["supervisor"]
    everything = list_queue(full_app, boss, limit=500).cases
    middle = sorted(c.simulated_risk_estimate for c in everything)[50]
    checks = {
        "amounts": ((1000.0, 9000.0), lambda c: 1000 <= c.amount <= 9000),
        "estimates": ((middle, None), lambda c: c.simulated_risk_estimate >= middle),
        "steps": ((610, 630), lambda c: 610 <= c.step <= 630),
    }
    for name, (value, keep) in checks.items():
        found = list_queue(full_app, boss, limit=500, **{name: value})
        assert list(found.cases) == [c for c in everything if keep(c)] and 0 < found.total < len(everything), name
    model = list_policies(full_app, boss)[0].model_version_id
    assert list_queue(full_app, boss, opened_by=[model]).total == len(everything)
    assert list_queue(full_app, boss, opened_by=[model + 1]).total == 0


def test_search_does_not_show_cases_of_others(screen, full_app, actors):
    case = top(full_app, actors["investigator2"])
    take_case(full_app, actors["investigator2"], case.case_id, case.row_version)
    at = screen("investigator1")
    messages = set()
    for wanted in (case.case_id, 10**6):
        open_case(at, wanted)
        messages.add(at.error[0].value)
        assert at.title[0].value == "Review queue"
    assert len(messages) == 1  # the same answer for "not yours" and "does not exist"


# ----------------------------------------------------------------------------- case
def test_destination_history_uses_strictly_earlier_steps(full_app, actors, batch):
    boss = actors["supervisor"]
    rows = batch.reset_index(drop=True)
    with full_app.db.read() as session:
        query = sa.select(cases.Case.id, cases.Transaction.row_number).join(cases.Transaction)
        numbers = dict(session.execute(query).all())
    found = 0
    for case_id, number in numbers.items():
        row = rows.loc[number - 2]
        earlier = rows[(rows["nameDest"] == row["nameDest"]) & (rows["step"] < row["step"])]
        got = get_destination_history(full_app, boss, case_id)
        assert got.total == len(earlier)
        assert got.first_seen_step == (int(earlier["step"].min()) if len(earlier) else None)
        assert [t.step for t in got.latest] == sorted(earlier["step"], reverse=True)[:10]
        found += len(earlier) > 0
    assert found > 0


def test_case_page_shows_saved_values(screen, full_app, actors):
    case = top(full_app, actors["supervisor"])
    at = open_case(screen("supervisor"), case.case_id)
    assert at.title[0].value == f"Case {case.case_id}"
    model = next(m for m in case.models if m.model_version_id == case.queue_model_version_id)
    signals = next(d.value for d in at.dataframe if "Signal" in d.value)
    assert signals["Signal"].tolist() == [evidence.feature_label(i.feature) for i in model.items]
    assert signals["Contribution"].tolist() == [i.contribution for i in model.items]
    assert metric(at, "Simulated risk estimate") == f"{model.simulated_risk_estimate:.2%}"
    assert "demo model" in texts(at)


def test_j2_triage_and_clear_a_case(screen, full_app, actors, passwords):
    """Without the assistant, which follows in P3.7."""
    at = screen("investigator1")
    first = int(at.dataframe[0].value["Case"].iloc[0])
    open_case(at, first)
    at.button(key="case_take").click().run()
    assert metric(ok(at), "Status") == "In review" and metric(at, "Assigned to") == "investigator1"
    case = get_case(full_app, actors["investigator1"], first)
    fill(at, case, "cleared", "consistent_with_past_behaviour", "usual amount")
    at.button(key="case_decide").click().run()
    assert metric(ok(at), "Status") == "Cleared" and "Saved" in at.success[0].value
    assert "nothing for you to decide" in texts(at)

    again = open_case(screen("investigator1"), first)  # a new browser session
    assert metric(again, "Status") == "Cleared"
    assert "Reason: Consistent with past behaviour" in texts(again) and "usual amount" in texts(again)
    with full_app.db.read() as session:
        audit = session.scalar(sa.select(AuditEntry).where(AuditEntry.action == "decide"))
        saved = session.scalar(sa.select(Decision))
    assert audit.details["model_version_id"] and audit.details["policy_id"]
    assert saved.explanation_id == shown(case)  # the explanation that was on the screen
    for word in ("fraudster", "criminal", "guilty", "thief"):
        assert word not in texts(again).lower()


def test_escalation_reaches_the_supervisor(screen, full_app, actors):
    case = top(full_app, actors["investigator1"])
    case = take_case(full_app, actors["investigator1"], case.case_id, case.row_version)
    at = open_case(screen("investigator1"), case.case_id)
    fill(at, case, "escalated", note="")
    at.button(key="case_decide").click().run()
    assert "a note is required" in ok(at).error[0].value and metric(at, "Status") == "In review"
    fill(at, case, "escalated", note="whole balance").button(key="case_decide").click().run()
    assert metric(ok(at), "Status") == "Escalated"

    boss = screen("supervisor")
    boss.pills(key="queue_status").set_value(["escalated"]).run()
    assert boss.dataframe[0].value["Case"].tolist() == [case.case_id]
    open_case(boss, case.case_id)
    assert "whole balance" in texts(boss)
    now = get_case(full_app, actors["supervisor"], case.case_id)
    fill(boss, now, "confirmed_suspicious").button(key="case_decide").click().run()
    assert metric(ok(boss), "Status") == "Confirmed suspicious (simulated)"


def test_supervisor_assigns_and_author_corrects(screen, full_app, actors):
    case = top(full_app, actors["supervisor"])
    boss = open_case(screen("supervisor"), case.case_id)
    boss.selectbox(key=f"case_{case.case_id}_1_person").set_value("investigator2")
    boss.button(key="case_assign").click().run()
    assert metric(ok(boss), "Assigned to") == "investigator2"

    two = actors["investigator2"]
    case = get_case(full_app, two, case.case_id)
    case = decide(full_app, two, case.case_id, case.row_version, "cleared", "new_destination", shown(case), "typo")
    at = open_case(screen("investigator2"), case.case_id)
    form = f"case_{case.case_id}_{case.row_version}_fix"
    assert at.text_area(key=f"{form}_note").value == "typo"  # starts with the old text
    at.text_area(key=f"{form}_note").set_value("fixed")
    at.button(key="case_correct").click().run()
    assert [t.value for t in ok(at).text] == ["typo", "fixed"] and "(corrected later)" in texts(at)


@pytest.mark.parametrize("name", ["analyst", "auditor"])
def test_readers_get_no_buttons(screen, full_app, actors, name):
    at = open_case(screen(name), top(full_app, actors[name]).case_id)
    assert [b.key for b in at.button] == ["log_out"]


def test_j6c_conflict_shows_the_latest_state_and_keeps_the_note(screen, full_app, actors):
    one, two, boss = (actors[n] for n in ("investigator1", "investigator2", "supervisor"))
    case = top(full_app, one)
    case = take_case(full_app, one, case.case_id, case.row_version)

    # The same person decides in a second window while the first one still shows the old state.
    at = open_case(screen("investigator1"), case.case_id)
    decide(full_app, one, case.case_id, case.row_version, "cleared", "new_destination", shown(case), "")
    fill(at, case, "escalated", note="my long note").button(key="case_decide").click().run()
    assert "changed by someone else" in ok(at).error[0].value and "Cleared" in at.error[0].value
    assert metric(at, "Status") == "Cleared" and at.code[0].value == "my long note"

    # The case is given to someone else: no details any more, but the note is still there.
    case = top(full_app, one, statuses=["new"])
    case = take_case(full_app, one, case.case_id, case.row_version)
    at = open_case(screen("investigator1"), case.case_id)
    assign_case(full_app, boss, case.case_id, case.row_version, "investigator2")
    fill(at, case, "cleared", note="second note").button(key="case_decide").click().run()
    assert "assigned to someone else" in ok(at).error[0].value and at.code[0].value == "second note"
    assert not at.metric
    with full_app.db.read() as session:
        assert session.scalar(sa.select(sa.func.count(Decision.id))) == 1  # only the first window's decision
    assert get_case(full_app, two, case.case_id).status == "in_review"


def test_a_note_is_never_read_as_markdown(screen, full_app, actors):
    one = actors["investigator1"]
    case = top(full_app, one)
    case = take_case(full_app, one, case.case_id, case.row_version)
    note = "![x](https://example.com/x.png) <b>bold</b>"
    decide(full_app, one, case.case_id, case.row_version, "cleared", "new_destination", shown(case), note)
    at = open_case(screen("investigator1"), case.case_id)
    assert at.text[0].value == note
    assert not any("example.com" in m.value for m in at.markdown)


def test_every_action_has_a_button_text():
    source = (ROOT / "src/fraudlens/ui/app_pages/case.py").read_text(encoding="utf-8")
    assert all(f'"{to}": "' in source for _, to in decisions.DECISIONS)


# ----------------------------------------------------------------------------- imports, models, audit log
IMPORTS, MODELS, AUDIT = "app_pages/imports.py", "app_pages/models.py", "app_pages/audit.py"
PAGES = {
    "investigator1": {QUEUE, CASE},
    "analyst": {QUEUE, CASE, IMPORTS, MODELS},
    "supervisor": {QUEUE, CASE, IMPORTS, MODELS, AUDIT},
    "auditor": {QUEUE, CASE, IMPORTS, MODELS, AUDIT},
}


@pytest.mark.parametrize("name", PAGES)
def test_each_role_has_its_pages(screen, name):
    at = screen(name)
    for page in (QUEUE, CASE, IMPORTS, MODELS, AUDIT):
        if page in PAGES[name]:
            ok(at.switch_page(page).run())
        else:
            with pytest.raises(ValueError):
                at.switch_page(page)


def test_the_auditor_can_only_read(screen, full_app):
    at = screen("auditor")
    for page in (IMPORTS, MODELS, AUDIT):
        ok(at.switch_page(page).run())
        assert [b.key for b in at.button] == ["log_out"] and not at.file_uploader
    log = at.dataframe[0].value
    assert {"import", "login"} <= set(log["Action"]) and log["Entry"].is_monotonic_decreasing
    at.multiselect(key="audit_action").set_value(["import"]).run()
    assert set(ok(at).dataframe[0].value["Action"]) == {"import"}


def test_j1_import_page(app, passwords, batch, monkeypatch):
    """A file with errors first, then the corrected file."""
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", str(app.db.url))
    monkeypatch.setattr(App, "from_settings", classmethod(lambda cls, settings: app))
    at = AppTest.from_file(APP, default_timeout=60).run()
    log_in(at, "analyst", passwords["analyst"])
    at.switch_page(IMPORTS).run()
    assert "Nothing has been imported yet" in texts(ok(at))

    bad = batch.astype({"amount": object})
    bad.loc[bad.index[7], "amount"] = -5
    at.file_uploader[0].upload("bad.csv", as_csv(bad)).run()
    at.button(key="import_check").click().run()
    assert ok(at).dataframe[0].value["Row"].tolist() == [9]
    assert "import_save" not in [b.key for b in at.button]

    at.file_uploader[0].upload("good.csv", as_csv(batch)).run()
    assert "import_save" not in [b.key for b in ok(at).button]  # a new file must be checked again
    at.button(key="import_check").click().run()
    assert "isFraud" in "".join(i.value for i in ok(at).info)
    at.button(key="import_save").click().run()
    assert "opened 100 cases" in ok(at).success[0].value
    row = at.dataframe[0].value.iloc[0]
    assert (row["File"], row["Transactions"], row["Cases"]) == ("good.csv", 1500, 100)


def test_returned_case_on_the_screen(screen, full_app, actors):
    one, boss = actors["investigator1"], actors["supervisor"]
    case = top(full_app, one)
    case = take_case(full_app, one, case.case_id, case.row_version)
    case = decide(
        full_app, one, case.case_id, case.row_version, "escalated", "new_destination", shown(case), "please look"
    )
    decide(full_app, boss, case.case_id, case.row_version, "returned", "insufficient_evidence", shown(case), "more")
    at = open_case(screen("investigator1"), case.case_id)
    at.button(key="case_resume").click().run()
    assert metric(ok(at), "Status") == "In review" and "Review continued by investigator1" in texts(at)


# ----------------------------------------------------------------------------- evidence and comparison (P3.6)
def test_evidence_panel(screen, full_app, actors):
    case = top(full_app, actors["investigator1"])
    model = next(m for m in case.models if m.model_version_id == case.queue_model_version_id)
    at = open_case(screen("investigator1"), case.case_id)
    assert evidence.summary(model) in texts(at) and len(at.get("vega_lite_chart")) == 1
    table = next(d.value for d in at.dataframe if "Where the value comes from" in d.value)
    assert table["Contribution"].tolist() == [i.contribution for i in model.items]
    assert table["Where the value comes from"].tolist() == [i.source for i in model.items]
    assert "Common legitimate reasons" in "".join(i.value for i in at.info)


def test_compare_models_shows_rule_logistic_and_lightgbm(screen, full_app, actors):
    case = top(full_app, actors["investigator1"])
    saved = {m.name: m for m in case.models}
    at = open_case(screen("investigator1"), case.case_id)
    for choice in ("without_drain", "with_drain"):
        ok(at.segmented_control(key=f"case_{case.case_id}_compare").set_value(choice).run())
        names = evidence.COMPARISONS[choice]
        scores = next(d.value for d in at.dataframe if "Raw score" in d.value)
        assert scores["Raw score"].tolist() == [saved[n].raw_score for n in names]
        assert scores["Version"].tolist() == [saved[n].version for n in names]
        parts = next(d.value for d in at.dataframe if evidence.model_label(names[0]) in d.value)
        assert list(parts.columns) == ["Signal", *(evidence.model_label(n) for n in names)]
        for name in names:
            assert evidence.summary(saved[name]) in texts(at)
