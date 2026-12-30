"""The start file for Streamlit Community Cloud (docs/deployment.md)."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest
import streamlit as st
from conftest import ROOT, USERS
from streamlit.testing.v1 import AppTest
from ui_helpers import log_in, metric, ok, open_case

from fraudlens.demo.online import OnlineSetupError, check_passwords
from fraudlens.settings import ARTIFACTS_KEY, DATABASE_KEY, ONLINE_KEY, SECRET_KEY

ONLINE = str(ROOT / "src" / "fraudlens" / "ui" / "online_app.py")


@pytest.fixture
def online(tmp_path, monkeypatch):
    """`online(passwords)` starts the app as the hosting service would, with a fresh cache."""
    for key in (DATABASE_KEY, SECRET_KEY, ARTIFACTS_KEY, ONLINE_KEY, "LLM_PROVIDER"):
        monkeypatch.setenv(key, "")  # the start file changes them; monkeypatch puts the old values back
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def start(passwords=None):
        st.cache_resource.clear()
        at = AppTest.from_file(ONLINE, default_timeout=90)
        if passwords is not None:
            at.secrets["passwords"] = passwords
        return at.run()

    yield start
    st.cache_resource.clear()


def test_the_online_demo_works_and_starts_new_every_time(online, tmp_path):
    passwords = {name: secrets.token_urlsafe(12) for name in USERS}
    before = {p.name for p in ROOT.iterdir()}
    at = ok(online(passwords))
    assert "reset when the app restarts" in at.info[0].value and "demo_users.txt" not in at.caption[0].value
    log_in(at, "investigator1", passwords["investigator1"])
    assert ok(at).title[0].value == "Review queue" and "reset when the app restarts" in at.info[0].value
    case_id = int(at.dataframe[0].value["Case"].iloc[0])
    open_case(at, case_id)
    at.button(key="case_take").click().run()
    assert metric(ok(at), "Status") == "In review"
    at.button(key="case_ask_why").click().run()
    assert any("No AI model is running" in w.value for w in ok(at).warning)
    first = os.environ[DATABASE_KEY]
    assert Path(first.removeprefix("sqlite:///")).is_relative_to(tmp_path)

    again = online(passwords)  # a restart: another database, and the decision is gone
    assert os.environ[DATABASE_KEY] != first
    log_in(again, "investigator1", passwords["investigator1"])
    assert metric(open_case(ok(again), case_id), "Status") == "New"
    assert {p.name for p in ROOT.iterdir()} == before  # nothing was written into the project folder


def test_without_secrets_the_owner_gets_a_hint(online):
    at = online()
    assert not at.exception and "docs/deployment.md" in at.error[0].value and not at.text_input


def test_password_problems_name_the_user_but_never_the_password():
    good = {name: "a-long-password-1" for name in USERS}
    assert check_passwords({**good, "other": "x"}) == good
    for wrong in (None, "text", {**good, "auditor": " "}, {**good, "auditor": 5}):
        with pytest.raises(OnlineSetupError, match="no password for: .*auditor"):
            check_passwords(wrong)
    with pytest.raises(OnlineSetupError, match="12 characters: analyst") as error:
        check_passwords({**good, "analyst": "short-pw"})
    assert "short-pw" not in str(error.value)


def test_the_start_file_finds_the_code_without_an_installed_package():
    """Community Cloud installs requirements.txt, which does not contain this project."""
    code = (
        "import runpy, sys\n"
        "try: runpy.run_path(sys.argv[1])\n"
        "except NameError: pass  # without a server st.stop() does not stop, so the script goes on without passwords\n"
        "print(sys.modules['fraudlens'].__file__)"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    out = subprocess.run([sys.executable, "-c", code, ONLINE], env=env, capture_output=True, text=True, check=False)
    assert str(ROOT / "src") in out.stdout, out.stderr[-1000:]


def test_hosting_files():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert "address" not in config["server"]  # localhost here would make the online app unreachable
    assert "--server.address localhost" in (ROOT / "Makefile").read_text(encoding="utf-8")
    assert (ROOT / "packages.txt").read_text(encoding="utf-8").split() == ["libgomp1"]
