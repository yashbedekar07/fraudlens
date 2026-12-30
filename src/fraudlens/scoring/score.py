"""Build features with the offline builder, score, explain, and save everything once.

A case page only reads what is saved here; nothing is calculated again later.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy.orm import Session

from fraudlens.db.schema import Explanation, Features, Score
from fraudlens.features.builder import build_features, load_registry
from fraudlens.models.registry import ModelBundle, feature_registry_info
from fraudlens.models.rules import RuleBaseline
from fraudlens.scoring.models import LoadedModel

BLOCK = 20_000  # rows held in memory as Python objects at the same time
DECIMALS = 8  # of a contribution


def feature_names() -> list[str]:
    """Every feature some model uses, each once."""
    return list(dict.fromkeys(name for names in load_registry().feature_sets.values() for name in names))


def app_features(hidden: pd.DataFrame, seen_before_file: np.ndarray) -> pd.DataFrame:
    """The offline builder sees only this file, so what happened before the file is added from the database."""
    X = build_features(hidden, feature_names()).X
    X["dest_seen_before"] = np.where(seen_before_file, 1, X["dest_seen_before"]).astype("int8")
    return X


def explain(bundle: ModelBundle, X: pd.DataFrame) -> tuple[np.ndarray, list[str], list[list], np.ndarray]:
    """(base, names, values per row, contributions). Base plus contributions equals the raw score."""
    if isinstance(bundle.model, RuleBaseline):
        fired = bundle.model.fired(X)[["large_amount", *(["takes_whole_balance"] * bundle.model.use_balance)]]
        hit = fired.to_numpy()
        # The score is the number of rules fired plus a part below 1 that grows with the amount.
        amount_part = np.where(hit.any(axis=1), bundle.model.score(X) - hit.sum(axis=1), 0.0)
        values = [[*row, a] for row, a in zip(hit.astype(int).tolist(), X["amount"].tolist(), strict=True)]
        return np.zeros(len(X)), [*fired.columns, "amount"], values, np.column_stack([hit.astype(float), amount_part])
    columns = X[list(bundle.features)]
    explanation = bundle.model.explain(columns)
    values = list(map(list, zip(*(columns[c].tolist() for c in columns), strict=True)))
    return explanation.base, list(columns), values, explanation.contributions.to_numpy()


def save_features(session: Session, ids: Sequence[int], X: pd.DataFrame) -> None:
    info = feature_registry_info()
    common = {"registry_version": info["version"], "registry_sha256": info["sha256"]}
    for start in range(0, len(X), BLOCK):
        part = X.iloc[start : start + BLOCK].to_dict("records")
        rows = [
            {"transaction_id": i, "values": v, **common} for i, v in zip(ids[start : start + BLOCK], part, strict=True)
        ]
        session.connection().execute(sa.insert(Features.__table__), rows)


def load_features(session: Session, ids: Sequence[int]) -> pd.DataFrame:
    """Saved features, in the order of `ids`."""
    query = sa.select(Features.transaction_id, Features.values).where(Features.transaction_id.in_(ids))
    found = dict(session.execute(query).all())
    X = pd.DataFrame([found[i] for i in ids], columns=feature_names())
    for name, field in load_registry().fields.items():
        if name in X and field.categories:
            X[name] = pd.Categorical(X[name], categories=list(field.categories))
    return X


def save_scores(session: Session, ids: Sequence[int], X: pd.DataFrame, model: LoadedModel) -> np.ndarray:
    """Score and explain every row with one model. Returns the raw scores."""
    raw = np.asarray(model.bundle.raw_score(X), dtype=float)
    if not np.isfinite(raw).all():
        raise ValueError(f"{model.row.name} produced a score that is not a number")
    estimate = [None] * len(X) if model.bundle.calibrator is None else model.bundle.calibrator.estimate(raw).tolist()
    version, connection = model.row.id, session.connection()
    connection.execute(
        sa.insert(Score.__table__),
        [
            {"transaction_id": i, "model_version_id": version, "raw_score": r, "simulated_risk_estimate": e}
            for i, r, e in zip(ids, raw.tolist(), estimate, strict=True)
        ],
    )
    for start in range(0, len(X), BLOCK):
        base, names, values, parts = explain(model.bundle, X.iloc[start : start + BLOCK])
        parts = np.round(parts, DECIMALS).tolist()
        rows = [
            {
                "transaction_id": i,
                "model_version_id": version,
                "base_value": b,
                "items": list(map(list, zip(names, v, c, strict=True))),
            }
            for i, b, v, c in zip(ids[start : start + BLOCK], base.tolist(), values, parts, strict=True)
        ]
        connection.execute(sa.insert(Explanation.__table__), rows)
    return raw


def score_saved_transactions(session: Session, model: LoadedModel) -> int:
    """Score everything this version has not scored yet, from the saved features. Used for a new model version."""
    done = sa.select(Score.transaction_id).where(Score.model_version_id == model.row.id)
    ids = list(
        session.scalars(
            sa.select(Features.transaction_id)
            .where(Features.transaction_id.not_in(done))
            .order_by(Features.transaction_id)
        )
    )
    for start in range(0, len(ids), BLOCK):
        part = ids[start : start + BLOCK]
        save_scores(session, part, load_features(session, part), model)
    return len(ids)
