"""Database schema, connection rules and append-only triggers (P3.1)."""

from __future__ import annotations

import importlib
import io
import sqlite3
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError

from fraudlens.db.engine import Database
from fraudlens.db.schema import APPEND_ONLY, Base, User, UTCDateTime
from fraudlens.settings import load_settings

NOW = "2026-12-30 12:00:00.000000"
ROWS = {
    "users": {"id": 1, "username": "u", "password_hash": "x", "role": "supervisor", "active": 1, "created_at": NOW},
    "import_batches": {
        "id": 1, "file_name": "f", "file_sha256": "0", "row_count": 1, "first_step": 1, "last_step": 1,
        "dropped_columns": "[]", "imported_by": 1, "created_at": NOW,
    },
    "transactions": {
        "id": 1, "batch_id": 1, "row_number": 2, "step": 1, "type": "TRANSFER", "amount": 5.0, "old_balance_org": 5.0,
        "old_balance_dest": 0.0, "origin_hash": "a", "dest_hash": "b", "fingerprint": "c",
    },
    "features": {"transaction_id": 1, "registry_version": 3, "registry_sha256": "0", "values": "{}"},
    "model_versions": {
        "id": 1, "name": "m", "version": "1", "sha256": "0", "is_demo": 1, "calibration": None, "registry_version": 3,
        "registry_sha256": "0", "feature_sources": "{}", "training_steps": "[1, 2]", "registered_by": 1,
        "created_at": NOW,
    },
    "scores": {"transaction_id": 1, "model_version_id": 1, "raw_score": 1.0, "simulated_risk_estimate": None},
    "explanations": {"id": 1, "transaction_id": 1, "model_version_id": 1, "base_value": 0.0, "items": "[]"},
    "policies": {
        "id": 1, "version": 1, "model_version_id": 1, "reviews_per_day": 5, "note": "", "created_by": 1,
        "created_at": NOW,
    },
    "cases": {
        "id": 1, "transaction_id": 1, "policy_id": 1, "status": "in_review", "assignee_id": 1, "row_version": 1,
        "created_at": NOW, "updated_at": NOW,
    },
    "assistant_transcripts": {
        "id": 1, "case_id": 1, "user_id": 1, "model_version_id": 1, "evidence_sha256": "0", "source": "template",
        "question": "q", "answer": "a", "created_at": NOW,
    },
    "decisions": {
        "id": 1, "case_id": 1, "author_id": 1, "from_status": "in_review", "to_status": "cleared", "reason_code": "x",
        "note": "first", "model_version_id": 1, "policy_id": 1, "explanation_id": 1, "transcript_id": 1,
        "corrects_id": None, "created_at": NOW,
    },
    "audit_log": {
        "id": 1, "at": NOW, "user_id": 1, "action": "x", "entity": None, "entity_id": None, "details": "{}",
    },
}  # fmt: skip


def insert(raw, table, _verb="INSERT", **changes):
    row = {**ROWS[table], **changes}
    names = ", ".join(f'"{c}"' for c in row)
    raw.execute(f"{_verb} INTO {table} ({names}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    database.upgrade()
    yield database
    database.close()


@pytest.fixture
def raw(db):
    """A plain sqlite3 connection without any of the app's settings, with one row in every table."""
    connection = sqlite3.connect(db.url.database, isolation_level=None)
    for table in ROWS:
        insert(connection, table)
    yield connection
    connection.close()


def test_all_planned_tables_exist(db):
    planned = set(ROWS)  # the 12 tables of the plan
    assert len(planned) == 12
    assert planned | {"known_destinations", "app_state"} == set(Base.metadata.tables)
    assert set(Base.metadata.tables) < set(sa.inspect(db.engine).get_table_names())


def test_migration_and_schema_are_the_same(db):
    with db.engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_downgrade_and_upgrade_again(db):
    db.downgrade("base")
    assert set(sa.inspect(db.engine).get_table_names()) == {"alembic_version"}
    db.upgrade()
    db.upgrade()  # nothing left to do
    assert "decisions" in sa.inspect(db.engine).get_table_names()


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_raw_sql_cannot_change_or_delete_history(raw, table):
    before = raw.execute(f"SELECT * FROM {table}").fetchall()
    column = [c for c in ROWS[table] if c not in ("id", "transaction_id")][0]
    for sql in (f'UPDATE {table} SET "{column}" = "{column}"', f"DELETE FROM {table}"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            raw.execute(sql)
    assert raw.execute(f"SELECT * FROM {table}").fetchall() == before


@pytest.mark.parametrize("table", ["decisions", "audit_log"])
def test_insert_or_replace_cannot_overwrite_history(raw, table):
    before = raw.execute(f"SELECT * FROM {table}").fetchall()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        insert(raw, table, "INSERT OR REPLACE")
    assert raw.execute(f"SELECT * FROM {table}").fetchall() == before


def test_a_correction_is_a_new_row_that_points_to_the_old_one(raw):
    insert(raw, "decisions", id=2, corrects_id=1, note="corrected")
    assert raw.execute("SELECT id, note, corrects_id FROM decisions").fetchall() == [
        (1, "first", None),
        (2, "corrected", 1),
    ]
    with pytest.raises(sqlite3.IntegrityError):
        insert(raw, "decisions", "INSERT OR REPLACE", id=3, corrects_id=1)  # would delete row 2
    with pytest.raises(sqlite3.IntegrityError):
        insert(raw, "decisions", id=3, corrects_id=1)


def test_foreign_keys_are_on_for_every_app_connection(db):
    for _ in range(2):
        with db.engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        db.engine.dispose()
    with pytest.raises(IntegrityError, match="FOREIGN KEY"), db.write() as session:
        session.execute(sa.text("INSERT INTO import_batches VALUES (1,'f','0',1,1,1,'[]',99,:now)"), {"now": NOW})


def test_wrong_values_are_rejected_by_the_database(raw):
    for table, change in [
        ("users", {"id": 2, "username": "v", "role": "admin"}),
        ("transactions", {"id": 2, "row_number": 3, "fingerprint": "d", "amount": -1}),
        ("policies", {"id": 2, "version": 2, "reviews_per_day": 0}),
    ]:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            insert(raw, table, **change)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        raw.execute("UPDATE cases SET status = 'new'")  # still has an assignee


def test_masked_columns_have_no_place_in_the_database():
    masked = {"isfraud", "isflaggedfraud", "newbalanceorig", "newbalancedest"}
    for table in Base.metadata.tables.values():
        assert not {c.name.replace("_", "").lower() for c in table.columns} & masked


def test_a_failed_write_saves_nothing(db):
    with pytest.raises(RuntimeError), db.write() as session:
        session.add(User(username="a", password_hash="x", role="auditor"))
        session.flush()
        raise RuntimeError
    with db.read() as session:
        assert session.scalar(sa.select(sa.func.count(User.id))) == 0


def test_times_are_utc_after_reading(db):
    with db.write() as session:
        session.add(User(username="a", password_hash="x", role="auditor"))
    with db.read() as session:
        assert session.scalar(sa.select(User.created_at)).tzinfo is UTC
    with pytest.raises(ValueError, match="time zone"):
        UTCDateTime().process_bind_param(datetime(2026, 1, 1), None)


def test_postgresql_sql_can_be_generated():
    """Portable means at least: valid DDL can be produced. It has not run on a real server."""
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer, "literal_binds": True}
    )
    migration = importlib.import_module("fraudlens.db.migrations.versions.0001_first_schema")
    with Operations.context(context):
        migration.upgrade()
    sql = buffer.getvalue()
    assert sql.count("CREATE TABLE") == len(Base.metadata.tables)
    assert sql.count("CREATE TRIGGER") == len(APPEND_ONLY)
    assert "WITHOUT ROWID" not in sql


def test_settings_from_env_file_and_default(tmp_path):
    env = tmp_path / ".env"
    env.write_text("FRAUDLENS_DATABASE_URL=sqlite:////x/y.db\nFRAUDLENS_ID_SECRET=abc\n", encoding="utf-8")
    assert load_settings(env, {}).database_url == "sqlite:////x/y.db"
    assert load_settings(env, {"FRAUDLENS_DATABASE_URL": "sqlite:////z.db"}).database_url == "sqlite:////z.db"
    default = load_settings(tmp_path / "none", {})
    assert default.database_url.endswith("/.local/share/fraudlens/fraudlens.db") and default.id_secret == ""
    assert "abc" not in repr(load_settings(env, {}))


def test_in_memory_database_is_refused():
    with pytest.raises(ValueError, match="database file"):
        Database("sqlite://")
