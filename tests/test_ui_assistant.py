"""Assistant on the case page (P3.7), with journeys J2 and J6a."""

from __future__ import annotations

import sqlalchemy as sa
from ui_helpers import fill, metric, ok, open_case, texts, top

from fraudlens.db.schema import Decision
from fraudlens.llm.providers import Ollama, Reply
from fraudlens.services.assistant import list_transcripts
from fraudlens.services.cases import get_case

ANSWER = "The transaction type raised the score most [type]. The model can be wrong [link](http://example.com)."


def test_j2_triage_ask_and_clear(screen, full_app, actors, monkeypatch):
    one = actors["investigator1"]
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    answer = "The transaction type raised the score most [type]. The model can be wrong."
    monkeypatch.setattr(Ollama, "chat", lambda *args: Reply(answer, (), {}))
    case_id = top(full_app, one).case_id
    at = open_case(screen("investigator1"), case_id)
    at.button(key="case_take").click().run()
    ok(at.button(key="case_ask_why").click().run())
    assert "raised the score most [Transaction type]" in texts(at) and "Written by ollama qwen3:4b" in texts(at)
    fill(at, get_case(full_app, one, case_id), "cleared").button(key="case_decide").click().run()
    assert metric(ok(at), "Status") == "Cleared"
    entry = list_transcripts(full_app, one, case_id)[0]
    with full_app.db.read() as session:
        decision = session.scalar(sa.select(Decision).where(Decision.case_id == case_id))
    assert decision.transcript_id == entry.transcript_id and decision.model_version_id and decision.policy_id


def test_j6a_without_a_model_the_page_shows_the_fixed_text(screen, full_app, actors):
    at = open_case(screen("investigator1"), top(full_app, actors["investigator1"]).case_id)
    at.text_input(key="case_question").set_value("What is unusual here?")
    ok(at.button(key="case_ask_submit").click().run())
    assert any("No AI model is running" in w.value for w in at.warning)
    assert "What is unusual here?" in texts(at) and "Fixed text, not written by an AI model" in texts(at)
    assert "case_take" in [b.key for b in at.button]


def test_a_question_about_guilt_gets_a_polite_refusal_and_the_evidence(screen, full_app, actors):
    at = open_case(screen("investigator1"), top(full_app, actors["investigator1"]).case_id)
    at.text_input(key="case_question").set_value("Is this person a fraudster?")
    ok(at.button(key="case_ask_submit").click().run())
    answer = next(t.value for t in at.text if t.value.startswith("Sorry, I cannot judge a person"))
    assert "The score was raised most by" in answer and "Evidence used: [" in answer


def test_wrong_settings_do_not_break_the_page(screen, full_app, actors, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    at = open_case(screen("investigator1"), top(full_app, actors["investigator1"]).case_id)
    ok(at.button(key="case_ask_innocent").click().run())
    assert any("Wrong assistant settings" in w.value for w in at.warning)


def test_questions_and_answers_are_plain_text(screen, full_app, actors, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setattr(Ollama, "chat", lambda *args: Reply(ANSWER, (), {}))
    at = open_case(screen("investigator1"), top(full_app, actors["investigator1"]).case_id)
    at.text_input(key="case_question").set_value("![x](http://example.com/a.png)")
    ok(at.button(key="case_ask_submit").click().run())
    assert not any("example.com" in m.value for m in at.markdown)


def test_readers_see_answers_but_cannot_ask(screen, full_app, actors):
    for name in ("analyst", "auditor"):
        at = open_case(screen(name), top(full_app, actors[name]).case_id)
        assert not {"case_ask_why", "case_ask_submit"} & {b.key for b in at.button}
        assert "No questions have been asked" in texts(at)
