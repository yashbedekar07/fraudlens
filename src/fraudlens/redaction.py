"""Remove account IDs, email addresses, passwords and tokens from log text (P3.4)."""

from __future__ import annotations

import logging
import re

RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    (re.compile(r"\b(bearer|basic)\s+[\w.~+/=-]+", re.IGNORECASE), r"\1 [token]"),
    (
        re.compile(r"(\w*(?:password|passwd|secret|token|api_?key)\w*['\"]?\s*[=:]\s*)(['\"]?)[^\s'\",;)}]+", re.I),
        r"\1\2[secret]",
    ),
    (re.compile(r"(://[^\s:/@]+:)[^\s@/]+@"), r"\1[secret]@"),  # user:password@host in a database URL
    (re.compile(r"\b(?:sk|ghp|gho|gsk|hf|github_pat)[-_][\w-]{8,}"), "[token]"),
    # Long random strings: keys, hashes of accounts, signed tokens. They always mix letters and digits.
    (re.compile(r"(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{32,}(?:\.[\w-]+)*"), "[token]"),
    (re.compile(r"(?<![A-Za-z0-9])[CM]\d+(?![A-Za-z0-9])"), "[account]"),  # PaySim IDs can be as short as C5
)


def redact(text: str) -> str:
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Works on the finished line, so arguments, exceptions and tracebacks are covered too."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(level: int = logging.INFO, handler: logging.Handler | None = None) -> logging.Handler:
    """Send all logs of the process, also those of libraries, through one redacting handler."""
    handler = handler or logging.StreamHandler()
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(level)
    return handler
