"""Scoring in the app (P3.3): same numbers as offline, stored explanations, policies and queue order."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
import sqlalchemy as sa
from conftest import as_csv

from fraudlens.data.split import Period
from fraudlens.db.schema import Case, Explanation, Features, ImportBatch, ModelVersion, Policy, Score, Transaction, User
from fraudlens.demo.models import train_demo_models
from fraudlens.eval.capacity import select_alerts
from fraudlens.eval.ranking import rank_order
from fraudlens.features.builder import build_features
from fraudlens.ingest.validation import ImportRejected
from fraudlens.models.registry import ModelRegistryError, list_versions, load_model
from fraudlens.scoring import models, queue, score
from fraudlens.scoring.pipeline import import_file

PER_DAY = 40


@pytest.fixture
def ready(db, demo_registry):
    """A database with models and a policy: lightgbm without_drain, 40 reviews per day."""
    with db.write() as session:
        session.add(User(id=1, username="analyst", password_hash="x", role="analyst"))
        session.flush()
        for name in models.MODEL_NAMES:
            models.register(session, name, "latest", demo_registry, 1)
        row = session.scalar(sa.select(ModelVersion).filter_by(name=queue.DEFAULT_MODEL))
        queue.add_policy(session, row, PER_DAY, "", 1)
    return db


@pytest.fixture(scope="session")
def file(synthetic) -> pd.DataFrame:
    """Two and a half days, with destinations that repeat and some equal amounts."""
    df = synthetic.head(1500).copy()
    df["step"] = np.sort(601 + df.index.to_numpy() % 60)
    df["nameDest"] = "C" + ((df.index**2) % 977).astype(str)
    df.loc[df.index % 5 == 0, "amount"] = 1000.0
    return df


def run(db, content, pseudonyms, registry):
    with db.write() as session:
        return import_file(session, content, "f.csv", pseudonyms, registry, 1)


def count(session, table):
    return session.scalar(sa.select(sa.func.count()).select_from(table))


def test_everything_saved_equals_the_offline_pipeline(ready, file, pseudonyms, demo_registry):
    result = run(ready, as_csv(file), pseudonyms, demo_registry)
    offline = build_features(file, score.feature_names()).X
    assert result.transactions == len(file) and len(result.models) == 6
    with ready.read() as session:
        ids = list(session.scalars(sa.select(Transaction.id).order_by(Transaction.row_number)))
        saved = score.load_features(session, ids)
        for name in offline:
            assert saved[name].tolist() == offline[name].tolist(), name
        for name in models.MODEL_NAMES:
            bundle, _ = load_model(name, root=demo_registry)
            query = sa.select(Score, Explanation).join(
                Explanation,
                (Explanation.transaction_id == Score.transaction_id)
                & (Explanation.model_version_id == Score.model_version_id),
            )
            query = query.join(ModelVersion, ModelVersion.id == Score.model_version_id)
            rows = session.execute(query.where(ModelVersion.name == name).order_by(Score.transaction_id)).all()
            raw = np.array([s.raw_score for s, _ in rows])
            assert raw.tolist() == bundle.raw_score(offline).tolist()
            total = [e.base_value + sum(item[2] for item in e.items) for _, e in rows]
            np.testing.assert_allclose(total, raw, atol=1e-6)
            if bundle.calibrator is None:
                assert {s.simulated_risk_estimate for s, _ in rows} == {None}
            else:
                assert [s.simulated_risk_estimate for s, _ in rows] == bundle.simulated_risk_estimate(offline).tolist()


def test_explanations_have_feature_value_contribution_and_source(ready, file, pseudonyms, demo_registry):
    run(ready, as_csv(file), pseudonyms, demo_registry)
    with ready.read() as session:
        for version in session.scalars(sa.select(ModelVersion)):
            explanation = session.scalar(sa.select(Explanation).filter_by(model_version_id=version.id).limit(1))
            values = session.get(Features, explanation.transaction_id).values
            assert version.is_demo and version.version.startswith("demo-")
            for name, value, contribution in explanation.items:
                assert version.feature_sources[name] and isinstance(contribution, float)
                assert name in ("large_amount", "takes_whole_balance") or value == values[name]


def test_history_before_the_file_is_used(ready, file, pseudonyms, demo_registry):
    run(ready, as_csv(file[file["step"] <= 630]), pseudonyms, demo_registry)
    run(ready, as_csv(file[file["step"] > 630]), pseudonyms, demo_registry)
    offline = build_features(file, ["dest_seen_before"]).X["dest_seen_before"].tolist()
    with ready.read() as session:
        ids = list(session.scalars(sa.select(Transaction.id).order_by(Transaction.id)))
        assert score.load_features(session, ids)["dest_seen_before"].tolist() == offline


# ----------------------------------------------------------------------------- queue
def queue_rows(db) -> list[int]:
    """Transaction IDs in queue order."""
    with db.read() as session:
        source, order = queue.queue_order(models.active_policy(session).model_version_id)
        return list(session.scalars(sa.select(Case.transaction_id).select_from(source).order_by(*order)))


@pytest.mark.parametrize("cut", [None, 612, 624, 640])
def test_cases_and_their_order_are_those_of_the_evaluation(ready, file, pseudonyms, demo_registry, cut):
    """One file, or two files cut in the middle of a day."""
    parts = [file] if cut is None else [file[file["step"] <= cut], file[file["step"] > cut]]
    opened = sum(run(ready, as_csv(p), pseudonyms, demo_registry).cases for p in parts)
    bundle, _ = load_model(queue.DEFAULT_MODEL, root=demo_registry)
    raw = bundle.raw_score(build_features(file, list(bundle.features)).X)
    alerts = select_alerts(raw, file["amount"], file["step"], Period("x", 601, 660), PER_DAY)
    assert opened == alerts.sum() == 40 + 40 + 20
    found = queue_rows(ready)
    if cut in (None, 624):  # at a day boundary nothing changes
        assert [i - 1 for i in found] == [i for i in rank_order(raw, file["amount"]).tolist() if alerts[i]]
    chosen = np.array(found) - 1
    assert (chosen == chosen[rank_order(raw[chosen], file["amount"].to_numpy()[chosen])]).all()


def test_equal_scores_are_ordered_by_amount_and_then_by_time(ready, file, pseudonyms, demo_registry):
    with ready.write() as session:
        rule = session.scalar(sa.select(ModelVersion).filter_by(name="rule_amount_only"))
        queue.add_policy(session, rule, 10_000, "", 1)
    run(ready, as_csv(file.iloc[::-1]), pseudonyms, demo_registry)  # latest rows first in the file
    with ready.read() as session:
        source, order = queue.queue_order(models.active_policy(session).model_version_id)
        columns = (Score.raw_score, Transaction.amount, Transaction.step, Transaction.id)
        rows = session.execute(sa.select(*columns).select_from(source).order_by(*order)).all()
    assert [tuple(r) for r in rows] == sorted(map(tuple, rows), key=lambda r: (-r[0], -r[1], r[2], r[3]))
    assert len({r[0] for r in rows}) < len(rows) and min(r[0] for r in rows) > 0  # ties, and no row without a rule


def test_policies_are_versioned_and_the_newest_is_active(ready):
    with ready.write() as session:
        row = session.scalar(sa.select(ModelVersion).filter_by(name="rule_baseline"))
        assert queue.add_policy(session, row, 7, "fewer reviews", 1).version == 2
        assert models.active_policy(session).reviews_per_day == 7
        assert count(session, Policy) == 2
        for wrong in (0, -1, 2.5, True):
            with pytest.raises(queue.PolicyError):
                queue.add_policy(session, row, wrong, "", 1)


# ----------------------------------------------------------------------------- failures and new versions
def test_a_changed_model_file_stops_the_import_and_saves_nothing(ready, file, pseudonyms, demo_registry, tmp_path):
    copy = tmp_path / "registry"
    shutil.copytree(demo_registry, copy)
    model_file = next((copy / "lightgbm_with_drain").glob("*/model.joblib"))
    model_file.write_bytes(model_file.read_bytes() + b"x")
    with pytest.raises(ModelRegistryError, match="SHA-256"):
        run(ready, as_csv(file), pseudonyms, copy)
    with ready.read() as session:
        assert {count(session, t) for t in (ImportBatch, Transaction, Features, Score, Explanation, Case)} == {0}


def test_another_model_under_the_same_version_is_refused(ready, file, pseudonyms, demo_registry, tmp_path):
    copy = tmp_path / "registry"
    shutil.copytree(demo_registry, copy)
    version = list_versions("lightgbm_with_drain", copy)[0]
    shutil.rmtree(copy / "lightgbm_with_drain" / version)
    shutil.copytree(copy / "lightgbm_without_drain" / version, copy / "lightgbm_with_drain" / version)
    with pytest.raises(ModelRegistryError, match="not the file that was registered"):
        run(ready, as_csv(file), pseudonyms, copy)


def test_bad_file_saves_nothing(ready, file, pseudonyms, demo_registry):
    broken = file.copy()
    broken.loc[broken.index[7], "type"] = "REFUND"
    with pytest.raises(ImportRejected) as error:
        run(ready, as_csv(broken), pseudonyms, demo_registry)
    assert [b.row_number for b in error.value.report.bad_rows] == [9]
    with ready.read() as session:
        assert count(session, Transaction) == count(session, Case) == 0


def test_a_new_version_scores_what_is_already_there(ready, file, pseudonyms, demo_registry, synthetic, tmp_path):
    run(ready, as_csv(file), pseudonyms, demo_registry)
    train_demo_models(synthetic, tmp_path, now=datetime(2099, 1, 1, tzinfo=UTC))
    name = queue.DEFAULT_MODEL
    with ready.write() as session:
        new, is_new = models.register(session, name, "latest", tmp_path, 1)
        assert is_new
        with pytest.raises(queue.PolicyError, match="has not scored"):
            queue.add_policy(session, new.row, 5, "", 1)
        assert score.score_saved_transactions(session, new) == len(file)
        assert score.score_saved_transactions(session, new) == 0
        old = session.scalar(sa.select(ModelVersion).filter_by(name=name).order_by(ModelVersion.id).limit(1))
        assert len(models.active_versions(session)) == 7  # the policy still uses the old version
        queue.add_policy(session, new.row, 5, "", 1)
        assert old.id not in [v.id for v in models.active_versions(session)]
        by_version = [
            list(
                session.scalars(sa.select(Score.raw_score).filter_by(model_version_id=v).order_by(Score.transaction_id))
            )
            for v in (old.id, new.row.id)
        ]
    assert by_version[0] == by_version[1]  # same data and seed, so the same scores from the saved features
