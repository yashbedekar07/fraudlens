"""Policies and the review queue.

A policy says which model orders the queue and how many cases per day (24 steps) are opened. Policies are never
changed: a new version is added, and the highest version is active.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy.orm import Session

from fraudlens.db.schema import Case, ImportBatch, ModelVersion, Policy, Score, Transaction
from fraudlens.eval.capacity import STEPS_PER_DAY, day_of
from fraudlens.eval.ranking import rank_order
from fraudlens.models.rules import RuleBaseline
from fraudlens.scoring.models import LoadedModel, active_policy

DEFAULT_MODEL = "lightgbm_without_drain"
DEFAULT_REVIEWS_PER_DAY = 500


class PolicyError(ValueError):
    """The policy cannot be used."""


def add_policy(session: Session, model: ModelVersion, reviews_per_day: int, note: str, user_id: int) -> Policy:
    if isinstance(reviews_per_day, bool) or not isinstance(reviews_per_day, int) or reviews_per_day < 1:
        raise PolicyError("reviews per day must be a whole number above 0")
    scored = sa.select(Score.transaction_id).where(Score.model_version_id == model.id)
    if session.scalar(sa.select(Case.id).where(Case.transaction_id.not_in(scored)).limit(1)) is not None:
        raise PolicyError(f"{model.name} {model.version} has not scored all cases")
    current = active_policy(session)
    policy = Policy(
        version=current.version + 1 if current else 1,
        model_version_id=model.id,
        reviews_per_day=reviews_per_day,
        note=note,
        created_by=user_id,
    )
    session.add(policy)
    session.flush()
    return policy


def queue_order(model_version_id: int) -> tuple[sa.Join, list]:
    """Join and ORDER BY for cases: raw score, then the larger amount, then the earlier row.

    The same order as `eval.ranking.rank_order` in the evaluation report. The simulated risk estimate is never used
    here, because calibration gives many cases the same value.
    """
    source = sa.join(Case, Transaction, Case.transaction_id == Transaction.id).join(
        Score, (Score.transaction_id == Transaction.id) & (Score.model_version_id == model_version_id)
    )
    return source, [Score.raw_score.desc(), Transaction.amount.desc(), Transaction.step, Transaction.id]


def allowed_cases(session: Session, days: Sequence[int], reviews_per_day: int) -> dict[int, int]:
    """Cases that may still be opened per day. Incomplete days get their share, as in the evaluation report."""
    hours: dict[int, set[int]] = defaultdict(set)
    for first, last in session.execute(sa.select(ImportBatch.first_step, ImportBatch.last_step)):
        steps = np.arange(first, last + 1)
        for day, step in zip(day_of(steps).tolist(), steps.tolist(), strict=True):
            hours[day].add(step)
    out = {}
    for day in days:
        first = day * STEPS_PER_DAY + 1
        opened = session.scalar(
            sa.select(sa.func.count(Case.id))
            .join(Transaction)
            .where(Transaction.step.between(first, first + STEPS_PER_DAY - 1))
        )
        capacity = int(np.floor(reviews_per_day * len(hours[day]) / STEPS_PER_DAY + 0.5))
        out[day] = max(capacity - opened, 0)
    return out


def open_cases(
    session: Session, hidden: pd.DataFrame, ids: Sequence[int], raw: np.ndarray, model: LoadedModel, policy: Policy
) -> int:
    """Open a case for the highest-ranked transactions of each day of a new file. Returns how many."""
    by_time = np.argsort(hidden["step"].to_numpy(), kind="stable")
    steps, amount, score = hidden["step"].to_numpy()[by_time], hidden["amount"].to_numpy()[by_time], raw[by_time]
    order = rank_order(score, amount)
    if isinstance(model.bundle.model, RuleBaseline):
        order = order[score[order] > 0]  # no rule fired: not an alert
    days = day_of(steps)[order]
    chosen = []
    for day, limit in allowed_cases(session, np.unique(day_of(steps)).tolist(), policy.reviews_per_day).items():
        chosen += by_time[order[days == day][:limit]].tolist()
    if chosen:
        session.execute(
            sa.insert(Case), [{"transaction_id": ids[i], "policy_id": policy.id, "status": "new"} for i in chosen]
        )
    return len(chosen)
