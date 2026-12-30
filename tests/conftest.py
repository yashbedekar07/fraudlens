"""Shared test helpers."""

from __future__ import annotations

import os
import secrets
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import sqlalchemy as sa

from fraudlens.db.engine import Database
from fraudlens.db.schema import ModelVersion, User
from fraudlens.demo.models import train_demo_models
from fraudlens.ingest.pseudonyms import Pseudonymizer
from fraudlens.scoring.models import MODEL_NAMES, register
from fraudlens.scoring.queue import DEFAULT_MODEL, add_policy
from fraudlens.services.access import Actor, App, create_user
from fraudlens.services.imports import import_transactions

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


# ----------------------------------------------------------------------------- the whole backend
USERS = {
    "investigator1": "investigator",
    "investigator2": "investigator",
    "supervisor": "supervisor",
    "analyst": "analyst",
    "auditor": "auditor",
}


@pytest.fixture(scope="session")
def batch(synthetic) -> pd.DataFrame:
    """Two and a half days, with destinations that repeat and some equal amounts."""
    df = synthetic.head(1500).copy()
    df["step"] = np.sort(601 + df.index.to_numpy() % 60)
    df["nameDest"] = "C" + ((df.index**2) % 977).astype(str)
    df.loc[df.index % 5 == 0, "amount"] = 1000.0
    return df


@pytest.fixture(scope="session")
def passwords() -> dict[str, str]:
    return {name: secrets.token_urlsafe(12) for name in USERS}


@pytest.fixture(scope="session")
def template(tmp_path_factory, demo_registry, pseudonyms, passwords) -> Path:
    """A database with users, demo models and a policy of 40 reviews per day, but no transactions."""
    path = tmp_path_factory.mktemp("template") / "app.db"
    database = Database(f"sqlite:///{path.as_posix()}")
    database.upgrade()
    with database.write() as session:
        users = {name: create_user(session, name, passwords[name], role) for name, role in USERS.items()}
        for name in MODEL_NAMES:
            register(session, name, "latest", demo_registry, users["analyst"].id)
        row = session.scalar(sa.select(ModelVersion).filter_by(name=DEFAULT_MODEL))
        add_policy(session, row, 40, "", users["supervisor"].id)
    _finish(database)
    return path


def _open_copy(source: Path, folder: Path) -> Database:
    shutil.copy(source, folder / "app.db")
    return Database(f"sqlite:///{(folder / 'app.db').as_posix()}")


def _finish(database: Database) -> None:
    """Move everything into the main file, so it can be copied."""
    with database.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    database.close()


def _actors(database: Database) -> dict[str, Actor]:
    with database.read() as session:
        return {u.username: Actor(u.id, u.username, u.role) for u in session.scalars(sa.select(User))}


@pytest.fixture(scope="session")
def full_template(tmp_path_factory, template, demo_registry, pseudonyms, batch) -> Path:
    """The same with one imported batch and 100 open cases."""
    database = _open_copy(template, tmp_path_factory.mktemp("full"))
    analyst = _actors(database)["analyst"]
    import_transactions(App(database, pseudonyms, demo_registry), analyst, as_csv(batch), "batch.csv")
    _finish(database)
    return Path(database.url.database)


@pytest.fixture
def app(tmp_path, template, demo_registry, pseudonyms):
    """The backend without transactions. Every test gets its own copy."""
    yield (app := App(_open_copy(template, tmp_path), pseudonyms, demo_registry))
    app.db.close()


@pytest.fixture
def full_app(tmp_path, full_template, demo_registry, pseudonyms):
    """The backend with 100 open cases. Use either this or `app` in a test."""
    yield (app := App(_open_copy(full_template, tmp_path), pseudonyms, demo_registry))
    app.db.close()


@pytest.fixture(scope="session")
def actors(template) -> dict[str, Actor]:
    database = Database(f"sqlite:///{template.as_posix()}")
    found = _actors(database)
    database.close()
    return found


# ----------------------------------------------------------------------------- screens
@pytest.fixture
def screen(full_app, passwords, monkeypatch):
    """`screen("investigator1")` gives a browser session of that user, on the queue page."""
    monkeypatch.setenv("FRAUDLENS_DATABASE_URL", str(full_app.db.url))
    monkeypatch.setenv("FRAUDLENS_ID_SECRET", secrets.token_urlsafe(48))
    monkeypatch.setenv("LLM_PROVIDER", "none")  # no test may depend on a model on this computer

    from streamlit.testing.v1 import AppTest
    from ui_helpers import APP, log_in, ok

    def start(username: str | None = None, password: str | None = None):
        at = AppTest.from_file(APP, default_timeout=30).run()
        if username:
            log_in(at, username, password or passwords[username])
        return ok(at)

    return start
