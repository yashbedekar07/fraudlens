"""Open the database, run migrations, and hand out sessions."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

MIGRATIONS = Path(__file__).parent / "migrations"
LOCK_WAIT_SECONDS = 60  # SQLite has one writer at a time; others wait this long before they get an error


class Database:
    """`read()` for queries, `write()` for changes. A write commits at the end or saves nothing at all."""

    def __init__(self, url: str) -> None:
        self.url = sa.make_url(url)
        self.is_sqlite = self.url.get_backend_name() == "sqlite"
        options: dict = {
            "hide_parameters": True,  # no values in error messages, so none in logs
            "json_serializer": lambda v: json.dumps(v, separators=(",", ":"), allow_nan=False),
        }
        if self.is_sqlite:
            if self.url.database in (None, "", ":memory:"):
                raise ValueError("the app needs a database file; an in-memory database is not shared")
            Path(self.url.database).parent.mkdir(parents=True, exist_ok=True)
            options["connect_args"] = {"timeout": LOCK_WAIT_SECONDS}
        self.engine = sa.create_engine(self.url, **options)
        if self.is_sqlite:
            sa.event.listen(self.engine, "connect", _prepare_sqlite)
            sa.event.listen(self.engine, "begin", _begin_sqlite)
        self._reader = sessionmaker(self.engine, expire_on_commit=False)
        self._writer = sessionmaker(self.engine.execution_options(fraudlens_write=True), expire_on_commit=False)

    @contextmanager
    def read(self) -> Iterator[Session]:
        with self._reader() as session:
            yield session

    @contextmanager
    def write(self) -> Iterator[Session]:
        with self._writer.begin() as session:
            yield session

    def upgrade(self, revision: str = "head") -> None:
        with self.engine.execution_options(fraudlens_write=True).begin() as connection:
            command.upgrade(_alembic_config(connection), revision)

    def downgrade(self, revision: str) -> None:
        with self.engine.execution_options(fraudlens_write=True).begin() as connection:
            command.downgrade(_alembic_config(connection), revision)

    def close(self) -> None:
        self.engine.dispose()


def _prepare_sqlite(connection, _record) -> None:
    connection.isolation_level = None  # Python must not start transactions itself; see _begin_sqlite
    for pragma in ("foreign_keys = ON", "recursive_triggers = ON", "journal_mode = WAL", "synchronous = NORMAL"):
        connection.execute(f"PRAGMA {pragma}")


def _begin_sqlite(connection: sa.Connection) -> None:
    """Writers take the lock at the start, so two of them wait for each other instead of failing halfway."""
    write = connection.get_execution_options().get("fraudlens_write", False)
    connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")


def _alembic_config(connection: sa.Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    config.attributes["connection"] = connection
    return config
