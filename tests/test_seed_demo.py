"""Demo database (P3.9). `--real` is tested here with synthetic rows in a Parquet file, never with PaySim."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import seed_demo
import sqlalchemy as sa
from conftest import ROOT, USERS, requires_parquet

from fraudlens.db.schema import Case, Features, Transaction
from fraudlens.services.access import App, login
from fraudlens.services.cases import get_case, list_queue
from fraudlens.services.models import list_models, list_policies
from fraudlens.settings import Settings, load_settings

SECRET = "x" * 40  # pragma: allowlist secret


def run(folder: Path, **options):
    options = {"demo_root": folder / "artifacts" / "demo_registry", **options}
    return seed_demo.seed(url(folder), SECRET, folder / "demo_users.txt", **options)


def url(folder: Path) -> str:
    return f"sqlite:///{(folder / 'app.db').as_posix()}"


def passwords(folder: Path) -> dict[str, str]:
    lines = (folder / "demo_users.txt").read_text(encoding="utf-8").splitlines()[1:]
    return {name: password for name, _, password in (line.split() for line in lines)}


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    folder = tmp_path_factory.mktemp("seed")
    return folder, run(folder)


def test_a_seeded_database_is_ready_to_use(seeded):
    folder, result = seeded
    assert 2500 < result.transactions < 3500 and result.cases == 1000 and result.report.warnings == []
    app = App.from_settings(Settings(url(folder), SECRET), folder / "artifacts")
    known = passwords(folder)
    assert {n: login(app, n, p).role for n, p in known.items()} == USERS and len(set(known.values())) == 5
    supervisor = login(app, "supervisor", known["supervisor"])
    policy = list_policies(app, supervisor)[0]
    assert (policy.model_name, policy.reviews_per_day, policy.is_demo) == ("lightgbm_without_drain", 500, True)
    assert all(m.is_demo and m.version.startswith("demo-") for m in list_models(app, supervisor))
    page = list_queue(app, supervisor, limit=500)
    case = get_case(app, supervisor, page.cases[0].case_id)
    assert page.total == 1000 and len(case.models) == 6
    with app.db.read() as session:
        rows = session.execute(
            sa.select(Transaction.type, Features.values)
            .join(Features)
            .join(Case, Case.transaction_id == Transaction.id)
        ).all()
    assert {v["dest_seen_before"] for _, v in rows} == {0, 1}  # the history from before the batch is used
    assert sum(t in ("TRANSFER", "CASH_OUT") for t, _ in rows) > 300  # a queue worth showing
    app.db.close()


def test_a_second_run_changes_nothing_and_reset_keeps_the_old_file(tmp_path):
    (tmp_path / "app.db").write_bytes(b"")  # an empty file is a valid SQLite database
    assert run(tmp_path) is None
    assert not (tmp_path / "demo_users.txt").exists()
    assert run(tmp_path, reset=True).cases == 1000
    assert len(list(tmp_path.glob("app-old-*.db"))) == 1
    assert not list(tmp_path.glob("*.new.db*"))


def test_a_failed_run_leaves_nothing_behind(tmp_path, monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("stopped")

    monkeypatch.setattr(seed_demo, "import_transactions", fail)
    with pytest.raises(RuntimeError):
        run(tmp_path)
    assert not (tmp_path / "app.db").exists() and not (tmp_path / "demo_users.txt").exists()


def test_real_option_explains_what_is_missing(tmp_path):
    with pytest.raises(seed_demo.SeedError, match="make evaluate"):
        run(tmp_path, real=True, real_root=tmp_path / "empty")


@requires_parquet
def test_real_option_takes_whole_steps_from_the_later_period(tmp_path, synthetic, demo_registry):
    with pytest.raises(seed_demo.SeedError, match="needs the PaySim data"):
        run(tmp_path, real=True, real_root=demo_registry, data=tmp_path / "none.parquet")
    synthetic.to_parquet(tmp_path / "x.parquet")
    result = run(tmp_path, real=True, real_root=demo_registry, data=tmp_path / "x.parquet", steps=24)
    assert result.transactions == synthetic["step"].between(601, 624).sum() > 0
    assert result.report.warnings == []  # no gap between the history and the batch


def test_env_file_gets_a_key_once_and_keeps_other_lines(tmp_path, monkeypatch):
    monkeypatch.delenv("FRAUDLENS_ID_SECRET", raising=False)
    env = tmp_path / ".env"
    env.write_text("FRAUDLENS_DATABASE_URL=sqlite:////a.db\nFRAUDLENS_ID_SECRET=\n", encoding="utf-8")
    assert seed_demo.ensure_secret(env) and not seed_demo.ensure_secret(env)
    text = env.read_text(encoding="utf-8")
    assert "FRAUDLENS_DATABASE_URL=sqlite:////a.db\n" in text and text.count("FRAUDLENS_ID_SECRET=") == 1
    assert len(load_settings(env, {}).id_secret) >= 32


def test_local_files_are_ignored_by_git():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    files = [
        "demo_users.txt",
        ".env",
        ".streamlit/secrets.toml",
        "fraudlens.db",
        "x.db-wal",
        "x.sqlite3",
        "artifacts/demo_registry/a.joblib",
    ]
    try:
        out = subprocess.run(["git", "check-ignore", *files], cwd=ROOT, capture_output=True, text=True, check=False)
    except OSError:
        pytest.skip("git is not installed")
    assert out.stdout.split() == files, sa.text(out.stderr)


def test_demo_files_do_what_the_demo_script_says(app, actors, tmp_path):
    from fraudlens.services.imports import check_transactions, import_transactions

    seed_demo.write_demo_files(tmp_path)
    good, bad = ((tmp_path / f"demo_batch{end}.csv").read_bytes() for end in ("", "_with_errors"))
    report = check_transactions(app, actors["analyst"], bad, "bad.csv")
    assert [b.row_number for b in report.bad_rows] == [5, 12, 27]
    assert import_transactions(app, actors["analyst"], good, "good.csv").transactions == 60
