"""Create the demo database: `make seed-demo` (P3.9).

    python scripts/seed_demo.py              # synthetic data and small demo models; needs nothing but this repository
    python scripts/seed_demo.py --real       # laptop only: one day of the real later period and the real models
    python scripts/seed_demo.py --reset      # start again; the old database is renamed, not deleted

Creates .env with a new random key if there is none, the five demo users, models, a policy of 500 reviews per day and
one imported batch. The passwords are random and are written only to demo_users.txt, which git ignores.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import sqlalchemy as sa
from make_fixture import DEFAULT_OUT, MAX_STEP, generate
from paysim_schema import invalid_mask

from fraudlens.data.split import DEFAULT_INPUT, load_config
from fraudlens.db.engine import Database
from fraudlens.db.schema import AppState
from fraudlens.demo.models import DEMO_ROOT, train_demo_models
from fraudlens.ingest.pseudonyms import Pseudonymizer
from fraudlens.ingest.store import load_history
from fraudlens.ingest.validation import COLUMNS
from fraudlens.models.registry import DEFAULT_ROOT, list_versions
from fraudlens.redaction import setup_logging
from fraudlens.scoring.models import MODEL_NAMES
from fraudlens.scoring.pipeline import ImportResult
from fraudlens.scoring.queue import DEFAULT_MODEL, DEFAULT_REVIEWS_PER_DAY
from fraudlens.services.access import REGISTRY_KEY, Actor, App, create_user
from fraudlens.services.imports import import_transactions
from fraudlens.services.models import register_model, set_policy
from fraudlens.settings import ENV_FILE, REPO_ROOT, SECRET_KEY, load_settings

PASSWORD_FILE = REPO_ROOT / "demo_users.txt"
DEMO_FILES = REPO_ROOT / "artifacts" / "demo_files"  # ignored by git
USERS = {
    "investigator1": "investigator",
    "investigator2": "investigator",
    "supervisor": "supervisor",
    "analyst": "analyst",
    "auditor": "auditor",
}
DEMO_SEED = 2027  # another seed than the fixture the demo models were trained on
DEMO_ROWS = 4_500
PAYMENTS_KEPT = 0.1
DEMO_STEPS = (601, 648)  # two full days after the test period
REAL_STEPS = 24


class SeedError(RuntimeError):
    pass


def ensure_secret(env_file: Path = ENV_FILE) -> bool:
    """Add a random key to .env if it has none. Existing lines are never changed. True if a key was added."""
    if load_settings(env_file).id_secret:
        return False
    old = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
    kept = [line for line in old.splitlines() if line.strip() != f"{SECRET_KEY}="]
    env_file.write_text("\n".join([*kept, f"{SECRET_KEY}={secrets.token_urlsafe(48)}", ""]), encoding="utf-8")
    env_file.chmod(0o600)
    return True


def synthetic_history_and_batch() -> tuple[pd.DataFrame, pd.DataFrame]:
    """The fixture up to step 600 as the past, and new synthetic rows for two days. Some destinations repeat."""
    fixture = pd.read_csv(DEFAULT_OUT)
    fixture = fixture[~invalid_mask(fixture)]
    history = fixture[fixture["step"] < DEMO_STEPS[0]]
    batch = generate(DEMO_SEED, DEMO_ROWS)
    batch = batch[~invalid_mask(batch)].reset_index(drop=True)
    # In the synthetic data only payments and frauds go to accounts with balance 0, so the demo model would fill the
    # queue with payments. Keeping few of them gives a queue with the types that matter.
    rng = np.random.default_rng(DEMO_SEED)
    batch = batch[(batch["type"] != "PAYMENT") | (rng.random(len(batch)) < PAYMENTS_KEPT)].reset_index(drop=True)
    first, last = DEMO_STEPS
    batch["step"] = first + (batch["step"] - 1) * (last - first + 1) // MAX_STEP  # keeps the order of the rows
    known = history["nameDest"][history["nameDest"].str.startswith("C")].to_numpy()
    again = rng.random(len(batch)) < 0.4
    again &= (batch["nameDest"].str.startswith("C") & (batch["isFraud"] == 0)).to_numpy()
    batch.loc[again, "nameDest"] = rng.choice(known, size=int(again.sum()))
    return history, batch


def real_history_and_batch(path: Path, steps: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The first steps of the later period, without gaps, so the destination history is exact."""
    if not path.exists():
        raise SeedError(f"{path} not found; --real needs the PaySim data (see data/README.md)")
    later = next(p for p in load_config().periods if p.name == "later")
    last = min(later.start + steps - 1, later.end)
    df = pd.read_parquet(path, columns=list(COLUMNS), filters=[("step", "<=", last)])
    return df[df["step"] < later.start], df[df["step"] >= later.start]


def seed(
    database_url: str,
    secret: str,
    password_file: Path | None,
    *,
    passwords: Mapping[str, str] | None = None,
    real: bool = False,
    reset: bool = False,
    data: Path = DEFAULT_INPUT,
    demo_root: Path = DEMO_ROOT,
    real_root: Path = DEFAULT_ROOT,
    steps: int = REAL_STEPS,
) -> ImportResult | None:
    """Build the database in a new file and move it into place at the end. None if there already is one.

    Without `passwords` they are random and written to `password_file`. The online demo passes its own.
    """
    url = sa.make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database:
        raise SeedError("the demo can only be created in an SQLite file")
    target = Path(url.database)
    if target.exists() and not reset:
        return None

    if real:
        root = real_root
        missing = [name for name in MODEL_NAMES if not list_versions(name, root)]
        if missing:
            raise SeedError(f"no trained models for {', '.join(missing)}; run `make evaluate` first")
        history, batch = real_history_and_batch(data, steps)
        file_name = "real later-period sample.csv"
    else:
        root = demo_root
        history, batch = synthetic_history_and_batch()
        fixture = pd.read_csv(DEFAULT_OUT)
        train_demo_models(fixture[~invalid_mask(fixture)].reset_index(drop=True), root)
        file_name = "synthetic demo batch.csv"

    building = target.with_name(target.name + ".new.db")
    for leftover in (building, *_side_files(building)):  # from an interrupted run of this script
        leftover.unlink(missing_ok=True)
    db = Database(url.set(database=building.as_posix()).render_as_string(hide_password=False))
    try:
        db.upgrade()
        app = App(db, Pseudonymizer(secret), root)
        passwords = dict(passwords or {name: secrets.token_urlsafe(12) for name in USERS})
        with db.write() as session:
            users = {n: create_user(session, n, passwords[n], role) for n, role in USERS.items()}
            actors = {n: Actor(u.id, n, u.role) for n, u in users.items()}
            session.add(AppState(key=REGISTRY_KEY, value=root.name))
            load_history(session, history[["step", "nameDest"]], app.pseudonyms, int(batch["step"].min()) - 1)
        ids = {name: register_model(app, actors["analyst"], name) for name in MODEL_NAMES}
        set_policy(app, actors["supervisor"], ids[DEFAULT_MODEL], DEFAULT_REVIEWS_PER_DAY, "Default policy")
        result = import_transactions(app, actors["analyst"], batch.to_csv(index=False).encode(), file_name)
        with db.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        db.close()

    if target.exists():
        old = target.with_name(f"{target.stem}-old-{datetime.now():%Y%m%d-%H%M%S}.db")
        with_wal = Database(database_url)
        with with_wal.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        with_wal.close()
        target.rename(old)
        print(f"the old database is now {old}")
    if password_file is not None:
        write_passwords(password_file, passwords)
    os.replace(building, target)
    return result


def _side_files(path: Path) -> list[Path]:
    return [path.with_name(path.name + end) for end in ("-wal", "-shm")]


def write_demo_files(folder: Path = DEMO_FILES) -> None:
    """Two small invented files for docs/demo.md: the day after the demo data, once correct and once with 3 errors."""
    rows = generate(DEMO_SEED + 1, 400)
    rows = rows[~invalid_mask(rows)]
    ranked = rows["type"].isin(["TRANSFER", "CASH_OUT"])
    good = pd.concat([rows[ranked].head(40), rows[~ranked].head(20)]).sample(frac=1, random_state=DEMO_SEED)
    good = good.reset_index(drop=True)
    good["step"] = DEMO_STEPS[1] + 1 + good.index * 24 // len(good)
    bad = good.astype(object)
    bad.loc[3, "amount"] = -5
    bad.loc[10, "type"] = "REFUND"
    bad.loc[25] = bad.loc[24]
    folder.mkdir(parents=True, exist_ok=True)
    good.to_csv(folder / "demo_batch.csv", index=False)
    bad.to_csv(folder / "demo_batch_with_errors.csv", index=False)


def write_passwords(path: Path, passwords: dict[str, str]) -> None:
    lines = [f"{name:15} {USERS[name]:13} {password}" for name, password in passwords.items()]
    path.write_text("\n".join(["username        role          password", *lines, ""]), encoding="utf-8")
    path.chmod(0o600)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--real", action="store_true", help="one day of the real later period and the real models")
    parser.add_argument("--reset", action="store_true", help="start again; the old database is renamed")
    args = parser.parse_args(argv)
    setup_logging()
    start = time.perf_counter()
    if ensure_secret():
        print(f"created a new secret key in {ENV_FILE}")
    settings = load_settings()
    try:
        result = seed(settings.database_url, settings.id_secret, PASSWORD_FILE, real=args.real, reset=args.reset)
    except SeedError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    write_demo_files()
    place = sa.make_url(settings.database_url).database
    if result is None:
        print(f"{place} already exists, nothing was changed. To start again: make seed-demo RESET=1")
        return 0
    kind = "real later-period rows, real models" if args.real else "synthetic rows, demo models"
    print(f"\ndatabase:   {place}")
    print(f"imported:   {result.transactions:,} {kind}")
    print(f"cases:      {result.cases:,} new, at most {DEFAULT_REVIEWS_PER_DAY} per day")
    for message in result.report.messages():
        print(f"note:       {message}")
    print(f"passwords:  {PASSWORD_FILE} (never commit or share this file)")
    print(f"time:       {time.perf_counter() - start:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
