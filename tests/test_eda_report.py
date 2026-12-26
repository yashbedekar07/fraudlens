"""eda_report.py on the synthetic fixture (fast; never touches real PaySim data or docs/)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import eda_report  # noqa: E402
from paysim_schema import COLUMNS  # noqa: E402

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "paysim_fixture.csv"
NOTEBOOK = REPO_ROOT / "notebooks" / "01_eda.ipynb"
SECTIONS = [
    "## 1. Class imbalance",
    "## 2. Amounts",
    "## 3. Fraud over time",
    "## 4. Balance fields",
    "## 5. isFlaggedFraud vs isFraud",
    "## 6. Merchant (M) vs customer (C)",
    "## 7. Repeat accounts",
    "## 8. Leakage",
    "## 9. Findings",
]


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    if not FIXTURE.exists():
        pytest.skip("fixture not generated (make fixture)")
    out = tmp_path_factory.mktemp("eda")
    md_path, fig_dir = out / "eda.md", out / "figures"
    stats = eda_report.run(FIXTURE, md_path, fig_dir)
    return stats, md_path.read_text(encoding="utf-8"), fig_dir


def test_report_has_every_section(report):
    _, md, _ = report
    for heading in SECTIONS:
        assert heading in md, heading
    assert "tests/fixtures/paysim_fixture.csv" in md
    assert "[split.md](split.md)" in md


def test_stats_match_fixture(report):
    stats, _, _ = report
    assert stats["rows"] == 5000
    assert stats["fraud"] > 0
    assert set(stats["fraud_types"]) <= {"TRANSFER", "CASH_OUT"}
    assert stats["invalid_rows"] > 0
    assert 5 <= len(eda_report.findings(stats)) <= 10


def test_leakage_table_covers_every_column(report):
    _, md, _ = report
    assert [row[0] for row in eda_report.LEAKAGE] == COLUMNS
    known = {row[0]: row[1] for row in eda_report.LEAKAGE}
    assert known["newbalanceOrig"] == known["newbalanceDest"] == known["isFlaggedFraud"] == "after"
    assert known["isFraud"] == "label"
    for column in COLUMNS:
        assert f"| {column} |" in md


def test_figures_are_small_pngs(report):
    _, md, fig_dir = report
    pngs = sorted(fig_dir.glob("*.png"))
    assert len(pngs) == 5
    for png in pngs:
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        assert png.stat().st_size < 200_000, png.name
        assert png.name in md


def test_notebook_outputs_are_cleared():
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None, "clear notebook outputs before committing"
