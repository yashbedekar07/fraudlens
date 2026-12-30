"""No account ID, email address, password or token may reach a log (P3.4)."""

from __future__ import annotations

import io
import logging
import re

import pytest
from conftest import as_csv

from fraudlens.redaction import redact, setup_logging
from fraudlens.services.access import LoginFailed, login
from fraudlens.services.imports import import_transactions


@pytest.fixture
def logs():
    """Everything the process logs at DEBUG level, through the app's own logging setup."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    stream = io.StringIO()
    setup_logging(logging.DEBUG, logging.StreamHandler(stream))
    yield stream
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("from C1000000001 to M1000000002", "from [account] to [account]"),
        ("short C5, quoted 'C84'", "short [account], quoted '[account]'"),
        ("to=C99 and id_M7", "to=[account] and id_[account]"),
        ("mail a.b+c@example.co.uk now", "mail [email] now"),
        ("Authorization: Bearer abc.def-123", "Authorization: Bearer [token]"),
        ("password=hunter2 next", "password=[secret] next"),
        ("{'api_key': 'abc123', 'x': 1}", "{'api_key': '[secret]', 'x': 1}"),  # pragma: allowlist secret
        ("FRAUDLENS_ID_SECRET=abc", "FRAUDLENS_ID_SECRET=[secret]"),
        ("postgresql://user:pw@host/db", "postgresql://user:[secret]@host/db"),  # pragma: allowlist secret
        ("ghp_abcdefgh1234 sk-abcdefgh1234", "[token] [token]"),
        ("hash 0123456789abcdef0123456789abcdef end", "hash [token] end"),
    ],
)  # fmt: skip
def test_redact(text, clean):
    assert redact(text) == clean


@pytest.mark.parametrize(
    "text",
    [
        "step 601: 1,500 rows in 2.5 s, CASH_OUT, model lightgbm_without_drain 20261230T121646Z",
        "uq_transactions_batch_id_row_number MCP C++ COMMIT",
    ],
)
def test_normal_text_stays_readable(text):
    assert redact(text) == text


def test_arguments_exceptions_and_other_loggers_are_covered(logs):
    logging.getLogger("some.library").warning("row of %s", "C1000000001")
    try:
        raise ValueError("bad account M1000000002 of someone@example.com")
    except ValueError:
        logging.getLogger("fraudlens").exception("failed")
    text = logs.getvalue()
    assert "Traceback" in text and "[account]" in text and "[email]" in text
    assert not re.search(r"[CM]\d{3,}|@example", text)


def test_a_whole_session_leaves_no_identifier_in_the_logs(logs, app, actors, batch, passwords):
    logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)  # logs every SQL statement
    try:
        login(app, "analyst", passwords["analyst"])
        with pytest.raises(LoginFailed):
            login(app, "someone@example.com", "C1000000001")
        import_transactions(app, actors["analyst"], as_csv(batch), "export of C1000000001.csv")
        with pytest.raises(ValueError):
            import_transactions(app, actors["analyst"], as_csv(batch), "again.csv")
    finally:
        logging.getLogger("sqlalchemy.engine").setLevel(logging.NOTSET)
    text = logs.getvalue()
    assert "import_transactions failed" in text and "INSERT INTO transactions" in text
    words = set(re.findall(r"\w+", text))
    assert not words & {*batch["nameOrig"], *batch["nameDest"], "C1000000001"}
    for secret in (*passwords.values(), "someone@example.com", *app.pseudonyms.accounts(batch["nameDest"][:50])):
        assert secret not in text
