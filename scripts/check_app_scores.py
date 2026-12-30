"""Compare the app with the offline pipeline on real PaySim rows, and time the import (P3.3). Laptop only, not in CI.

    python scripts/check_app_scores.py

Loads the destination history of steps 1-500, imports the first 100,000 rows of the test period through the app, and
compares every feature, raw score and estimate with the offline builder and models. It never reads a label and
calculates no quality metric, so it cannot influence any choice.
"""

from __future__ import annotations

import argparse
import secrets
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
import sqlalchemy as sa

from fraudlens.data.split import DEFAULT_INPUT
from fraudlens.db.engine import Database
from fraudlens.db.schema import Explanation, Score, Transaction, User
from fraudlens.features.builder import build_features
from fraudlens.ingest import store
from fraudlens.ingest.pseudonyms import Pseudonymizer
from fraudlens.ingest.validation import COLUMNS
from fraudlens.models.registry import DEFAULT_ROOT
from fraudlens.scoring import models, queue, score
from fraudlens.scoring.pipeline import import_file

HISTORY_UNTIL = 500


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--registry", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    timeline = pd.read_parquet(DEFAULT_INPUT, columns=list(COLUMNS), filters=[("step", "<=", 600)])
    past = timeline[timeline["step"] <= HISTORY_UNTIL]
    rows = timeline.iloc[len(past) : len(past) + args.rows]
    assert rows["step"].min() == HISTORY_UNTIL + 1
    pseudonyms = Pseudonymizer(secrets.token_urlsafe(48))

    with tempfile.TemporaryDirectory() as folder:  # in the Linux temp folder, deleted afterwards
        db = Database(f"sqlite:///{folder}/check.db")
        db.upgrade()
        with db.write() as session:
            user = User(username="check", password_hash="-", role="analyst")
            session.add(user)
            session.flush()
            count = store.load_history(session, past[["step", "nameDest"]], pseudonyms, HISTORY_UNTIL)
            loaded = [models.register(session, n, "latest", args.registry, user.id)[0] for n in models.MODEL_NAMES]
            default = next(m for m in loaded if m.row.name == queue.DEFAULT_MODEL)
            queue.add_policy(session, default.row, queue.DEFAULT_REVIEWS_PER_DAY, "", user.id)
        before = _size(folder)
        content = rows.to_csv(index=False).encode()
        start = time.perf_counter()
        with db.write() as session:
            result = import_file(session, content, "test-rows.csv", pseudonyms, args.registry, user.id)
        seconds = time.perf_counter() - start
        print(f"history: {count:,} destinations")
        print(f"import and scoring: {result.transactions:,} rows, {len(loaded)} models, {seconds:.1f} s")
        print(f"cases opened: {result.cases}; database grew by {(_size(folder) - before) / 1e6:.0f} MB")

        offline = build_features(timeline, score.feature_names()).X.loc[rows.index].reset_index(drop=True)
        ok = True
        with db.read() as session:
            ids = list(session.scalars(sa.select(Transaction.id).order_by(Transaction.row_number)))
            app = pd.concat([score.load_features(session, ids[i : i + 20_000]) for i in range(0, len(ids), 20_000)])
            app = app.reset_index(drop=True)
            for name in offline:
                same = (offline[name].astype(object) == app[name].astype(object)).to_numpy()
                ok &= bool(same.all())
                print(f"  feature {name:26} equal in {same.sum():,} of {len(same):,} rows")
            for m in loaded:
                query = (
                    sa.select(Score.raw_score, Score.simulated_risk_estimate, Explanation.base_value, Explanation.items)
                    .join(Explanation, (Explanation.transaction_id == Score.transaction_id)
                          & (Explanation.model_version_id == Score.model_version_id))
                    .where(Score.model_version_id == m.row.id).order_by(Score.transaction_id)
                )  # fmt: skip
                raw, estimate, base, items = zip(*session.execute(query), strict=True)
                expected = m.bundle.raw_score(offline)
                gap = float(np.max(np.abs(np.array(raw) - expected)))
                total = np.array(base) + np.array([sum(i[2] for i in row) for row in items])
                explained = float(np.max(np.abs(total - np.array(raw))))
                gap_estimate = 0.0
                if m.bundle.calibrator is not None:
                    gap_estimate = float(np.max(np.abs(np.array(estimate) - m.bundle.simulated_risk_estimate(offline))))
                ok &= gap == 0 and gap_estimate == 0 and explained < 1e-6
                print(f"  {m.row.name:24} largest difference: raw score {gap:g}, estimate {gap_estimate:g}, "
                      f"explanation total {explained:.1g}")  # fmt: skip
        db.close()
    print("SAME AS OFFLINE" if ok else "DIFFERENT FROM OFFLINE")
    return 0 if ok else 1


def _size(folder: str) -> int:
    return sum(p.stat().st_size for p in Path(folder).iterdir())


if __name__ == "__main__":
    sys.exit(main())
