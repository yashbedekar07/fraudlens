"""Helpers shared by the pages: open the app, the logged-in user, messages and texts."""

from __future__ import annotations

import logging

import streamlit as st

from fraudlens import evidence
from fraudlens.eval.capacity import STEPS_PER_DAY
from fraudlens.redaction import setup_logging
from fraudlens.scoring.models import DEMO_PREFIX
from fraudlens.services.access import Actor, App, NotReady
from fraudlens.settings import SettingsError, load_settings

log = logging.getLogger("fraudlens.ui")

QUEUE_PAGE, CASE_PAGE = "app_pages/queue.py", "app_pages/case.py"
IMPORTS_PAGE, MODELS_PAGE, AUDIT_PAGE = "app_pages/imports.py", "app_pages/models.py", "app_pages/audit.py"

ONLINE_NOTICE = "**Online demo.** All decisions and imports are reset when the app restarts. Upload only invented data."
UNEXPECTED = "Something went wrong, and this action was not completed. Reload the page and log in again to go on."
BANNER = (
    "**Simulated risk estimate, not an allegation.** All data is synthetic. A score describes a transaction and "
    "never says that a person committed fraud."
)


@st.cache_resource(show_spinner="Opening the database")
def _open(database_url: str) -> App:
    setup_logging()
    return App.open(load_settings())


def open_app() -> App:
    """Raises NotReady with a message for the user."""
    try:
        settings = load_settings()
    except SettingsError as error:
        raise NotReady(str(error)) from error
    App.check(settings)
    return _open(settings.database_url)


def is_online() -> bool:
    return load_settings().online


def report_unexpected(where: str) -> str:
    """Call this in an `except` block. The details go to the redacted log, the user gets a text without them."""
    log.exception("%s failed", where)
    return UNEXPECTED


def actor() -> Actor:
    return st.session_state["actor"]


def model_label(name: str, version: str) -> str:
    demo = " (demo model)" if version.startswith(DEMO_PREFIX) else ""
    return f"{evidence.model_label(name)}{demo}"


def when(step: int) -> str:
    """A PaySim step is one hour; step 1 is the first hour of day 1."""
    day, hour = divmod(step - 1, STEPS_PER_DAY)
    return f"Day {day + 1}, hour {hour + 1}"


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
