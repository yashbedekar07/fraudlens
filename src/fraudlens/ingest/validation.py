"""Check a PaySim-shaped CSV. Every bad row is reported with its line number and all its reasons.

Reasons never repeat a value from the file, so a report cannot leak an account ID. The masked columns are dropped
before any value of them is looked at.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from fraudlens.data.split import load_config
from fraudlens.db.schema import TYPES

COLUMNS = ("step", "type", "amount", "nameOrig", "oldbalanceOrg", "nameDest", "oldbalanceDest")
MASKED = ("isFraud", "isFlaggedFraud", "newbalanceOrig", "newbalanceDest")
MONEY = ("amount", "oldbalanceOrg", "oldbalanceDest")
ACCOUNTS = ("nameOrig", "nameDest")
MAX_MONEY = 1e10  # PaySim stays below 4e8; the limit keeps sums exact
MAX_BYTES = 200 * 1024 * 1024
MAX_ROWS = 500_000

WHOLE = re.compile(r"\d{1,9}", re.ASCII)
NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d{1,3})?", re.ASCII)
ACCOUNT = re.compile(r"[CM]\d{1,15}", re.ASCII)


@dataclass(frozen=True)
class BadRow:
    row_number: int  # line in the file; the header is line 1
    reasons: tuple[str, ...]


@dataclass
class Report:
    file_name: str
    file_sha256: str = ""
    row_count: int = 0
    file_errors: list[str] = field(default_factory=list)
    bad_rows: list[BadRow] = field(default_factory=list)
    dropped_columns: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.file_errors and not self.bad_rows

    def messages(self) -> list[str]:
        """Plain text for the user: errors first, then what was dropped, then warnings."""
        out = [*self.file_errors, *(f"Row {b.row_number}: {'; '.join(b.reasons)}" for b in self.bad_rows)]
        if self.dropped_columns:
            names = ", ".join(self.dropped_columns)
            out.append(f"Dropped and not saved: {names}. They are only known after the transaction.")
        return out + self.warnings


class ImportRejected(ValueError):
    """The file has errors. Nothing was saved."""

    def __init__(self, report: Report) -> None:
        self.report = report
        count = len(report.bad_rows)
        super().__init__("; ".join(report.file_errors) or f"{count} bad row{'s' if count != 1 else ''}")


def last_step() -> int:
    return max(p.end for p in load_config().periods)


def parse(content: bytes, file_name: str) -> tuple[pd.DataFrame, Report]:
    """Rows with their line number in `row_number`. The table is only complete if the report is ok."""
    report = Report(file_name, hashlib.sha256(content).hexdigest())
    empty = pd.DataFrame(columns=["row_number", *COLUMNS])
    if len(content) > MAX_BYTES:
        report.file_errors.append(f"The file is larger than {MAX_BYTES // 1024**2} MB")
        return empty, report
    try:
        lines = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header = [h.strip() for h in next(lines, [])]
        report.file_errors += _check_header(header)
        if report.file_errors:
            return empty, report
        report.dropped_columns = [c for c in header if c in MASKED]
        numbers, rows, wrong_length = [], [], {}
        for values in lines:
            if not values:  # an empty line
                continue
            report.row_count += 1
            if report.row_count > MAX_ROWS:
                report.file_errors.append(f"The file has more than {MAX_ROWS:,} rows; split it")
                return empty, report
            if len(values) == len(header):
                numbers.append(lines.line_num)
                rows.append(values)
            else:
                wrong_length[lines.line_num] = [f"has {len(values)} values, expected {len(header)}"]
    except UnicodeDecodeError:
        report.file_errors.append("The file is not UTF-8 text")
        return empty, report
    except csv.Error:
        report.file_errors.append(f"The file is not a readable CSV (near line {lines.line_num})")
        return empty, report
    if not report.row_count:
        report.file_errors.append("The file has no rows")
        return empty, report

    columns = dict(zip(header, zip(*rows, strict=True), strict=True)) if rows else {}
    table, problems = _check_values({c: [v.strip() for v in columns.get(c, ())] for c in COLUMNS}, numbers)
    problems.update(wrong_length)
    report.bad_rows = [BadRow(n, tuple(problems[n])) for n in sorted(problems)]
    return table, report


def _check_header(header: list[str]) -> list[str]:
    errors = []
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        errors.append(f"Missing columns: {', '.join(missing)}")
    if len(set(header)) != len(header):
        errors.append("A column name appears more than once")
    unknown = sum(c not in COLUMNS and c not in MASKED for c in header)
    if unknown:
        errors.append(f"{unknown} unknown column(s); expected only {', '.join((*COLUMNS, *MASKED))}")
    return errors


def _check_values(columns: dict[str, list[str]], numbers: list[int]) -> tuple[pd.DataFrame, dict[int, list[str]]]:
    problems: dict[int, list[str]] = {}
    parsed: dict[str, list] = {"row_number": numbers}
    end = last_step()

    def read(name: str, convert: Callable[[str], tuple[object, str | None]]) -> None:
        values = []
        for number, text in zip(numbers, columns[name], strict=True):
            value, problem = convert(text)
            values.append(value)
            if problem:
                problems.setdefault(number, []).append(f"{name} {problem}")
        parsed[name] = values

    def step(text: str) -> tuple[object, str | None]:
        if not WHOLE.fullmatch(text):
            return 0, "is missing" if not text else "is not a whole number"
        return int(text), None if 1 <= int(text) <= end else f"is outside 1 to {end}"

    def money(text: str) -> tuple[object, str | None]:
        if not NUMBER.fullmatch(text):
            return 0.0, "is missing" if not text else "is not a number"
        value = float(text) + 0.0  # -0.0 becomes 0.0
        if value < 0:
            return value, "is negative"
        return value, f"is above {MAX_MONEY:,.0f}" if value > MAX_MONEY else None

    def kind(text: str) -> tuple[object, str | None]:
        return text, None if text in TYPES else ("is missing" if not text else "is unknown")

    def account(text: str) -> tuple[object, str | None]:
        return text, None if ACCOUNT.fullmatch(text) else ("is missing" if not text else "is not a valid account ID")

    for name in COLUMNS:
        read(name, step if name == "step" else money if name in MONEY else account if name in ACCOUNTS else kind)
    table = pd.DataFrame(parsed, columns=["row_number", *COLUMNS])

    first: dict[tuple, int] = {}
    for row in table[["row_number", *COLUMNS]].itertuples(index=False, name=None):
        original = first.setdefault(row[1:], row[0])
        if original != row[0] and row[0] not in problems:
            problems[row[0]] = [f"is a duplicate of row {original}"]
    return table, problems
