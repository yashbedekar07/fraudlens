"""Imports, models, audit log and the evidence panel (P3.6) with Streamlit's AppTest."""

from __future__ import annotations

import pytest
from conftest import as_csv
from streamlit.testing.v1 import AppTest
from ui_helpers import APP, CASE, QUEUE, log_in, metric, ok, open_case, shown, texts, top

from fraudlens import evidence
from fraudlens.services.access import App
from fraudlens.services.decisions import decide, take_case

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
