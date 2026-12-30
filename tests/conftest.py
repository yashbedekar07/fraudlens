"""Shared test helpers."""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

import pandas as pd
import pytest

from fraudlens.db.engine import Database
from fraudlens.demo.models import train_demo_models
from fraudlens.ingest.pseudonyms import Pseudonymizer

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "paysim_fixture.csv"
sys.path.insert(0, str(ROOT / "scripts"))


def _parquet_available() -> bool:
    try:
        import pyarrow.parquet  # noqa: F401
    except ImportError:
        return False
    return True


# Windows Application Control can block pyarrow's Parquet DLL on a dev machine. Skip there, never in CI
# (GitHub Actions sets CI=true, so a broken Parquet engine fails the build instead of hiding).
requires_parquet = pytest.mark.skipif(
    not _parquet_available() and not os.environ.get("CI"),
    reason="pyarrow.parquet cannot load on this machine (blocked DLL?); CI always runs this test",
)


@pytest.fixture
def db(tmp_path):
    """An empty, migrated database."""
    database = Database(f"sqlite:///{(tmp_path / 'app.db').as_posix()}")
    database.upgrade()
    yield database
    database.close()


@pytest.fixture(scope="session")
def pseudonyms() -> Pseudonymizer:
    return Pseudonymizer(secrets.token_urlsafe(48))  # a new key per run; no test may depend on its value


@pytest.fixture(scope="session")
def synthetic() -> pd.DataFrame:
    """The valid rows of the synthetic fixture."""
    from paysim_schema import invalid_mask

    df = pd.read_csv(FIXTURE)
    return df[~invalid_mask(df)].reset_index(drop=True)


def as_csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode()


@pytest.fixture(scope="session")
def demo_registry(tmp_path_factory, synthetic) -> Path:
    """Model registry with the six demo models."""
    root = tmp_path_factory.mktemp("registry")
    train_demo_models(synthetic, root)
    return root
