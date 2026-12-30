"""Helpers shared by the pages: open the app, the logged-in user, messages and texts."""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
import streamlit as st

from fraudlens.eval.capacity import STEPS_PER_DAY
from fraudlens.redaction import setup_logging
from fraudlens.scoring.models import DEMO_PREFIX
from fraudlens.services.access import Actor, App
from fraudlens.settings import load_settings

QUEUE_PAGE, CASE_PAGE = "app_pages/queue.py", "app_pages/case.py"
IMPORTS_PAGE, MODELS_PAGE, AUDIT_PAGE = "app_pages/imports.py", "app_pages/models.py", "app_pages/audit.py"

BANNER = (
    "**Simulated risk estimate, not an allegation.** All data is synthetic. A score describes a transaction and "
    "never says that a person committed fraud."
)
MODEL_LABELS = {
    "rule_baseline": "Rule: whole balance",
    "rule_amount_only": "Rule: amount only",
    "logistic_with_drain": "Logistic regression, with balance signal",
    "logistic_without_drain": "Logistic regression",
    "lightgbm_with_drain": "LightGBM, with balance signal",
    "lightgbm_without_drain": "LightGBM",
}


class NotReady(RuntimeError):
    """There is no database to show yet."""


@st.cache_resource(show_spinner="Opening the database")
def _open(database_url: str) -> App:
    setup_logging()
    return App.from_settings(load_settings())


def open_app() -> App:
    settings = load_settings()
    url = sa.make_url(settings.database_url)
    # Opening a missing SQLite file would create an empty one, so look first.
    if url.get_backend_name() == "sqlite" and not Path(url.database or "").is_file():
        raise NotReady("There is no database yet. Run `make seed-demo` and reload this page.")
    try:
        return _open(settings.database_url)
    except sa.exc.OperationalError as error:
        raise NotReady("The database cannot be read. Run `make seed-demo RESET=1` and restart the app.") from error


def actor() -> Actor:
    return st.session_state["actor"]


def model_label(name: str, version: str) -> str:
    demo = " (demo model)" if version.startswith(DEMO_PREFIX) else ""
    return f"{MODEL_LABELS.get(name, name)}{demo}"


def when(step: int) -> str:
    """A PaySim step is one hour; step 1 is the first hour of day 1."""
    day, hour = divmod(step - 1, STEPS_PER_DAY)
    return f"Day {day + 1}, hour {hour + 1}"


def plain(value: object) -> str:
    return f"{value:,.2f}" if isinstance(value, float) else str(value)


def money(value: float) -> str:
    return f"{value:,.2f}"


# ----------------------------------------------------------------------------- messages that survive a rerun
def flash(kind: str, message: str, note: str = "") -> None:
    """Shown once on the next run of the page. `note` is text the user typed; it is never read as Markdown."""
    st.session_state["flash"] = (kind, message, note)


def show_flash() -> None:
    kind, message, note = st.session_state.pop("flash", (None, "", ""))
    if kind:
        {"success": st.success, "error": st.error, "warning": st.warning}[kind](message)
    if note:
        st.caption("Your note was not saved. Copy it from here if you still need it:")
        st.code(note, language=None, wrap_lines=True)
