"""Alembic environment. `Database.upgrade()` passes a connection; the `alembic` command opens its own."""

from alembic import context

from fraudlens.db.schema import Base

connection = context.config.attributes.get("connection")


def run(conn) -> None:
    context.configure(connection=conn, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("offline mode is not supported; run the migration on a database")
if connection is not None:
    run(connection)
else:
    from fraudlens.db.engine import Database
    from fraudlens.settings import load_settings

    engine = Database(load_settings().database_url).engine
    with engine.execution_options(fraudlens_write=True).begin() as conn:
        run(conn)
