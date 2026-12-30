"""Models known to the database. They are loaded only through the model registry, with its SHA-256 check."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import Session

from fraudlens.db.schema import ModelVersion, Policy
from fraudlens.features.builder import load_registry
from fraudlens.models.registry import ModelBundle, ModelRegistryError, load_model
from fraudlens.models.rules import RULES, RuleBaseline

MODEL_NAMES = (
    "rule_baseline",
    "rule_amount_only",
    "logistic_with_drain",
    "logistic_without_drain",
    "lightgbm_with_drain",
    "lightgbm_without_drain",
)
DEMO_PREFIX = "demo-"  # versions trained on the synthetic fixture


@dataclass(frozen=True)
class LoadedModel:
    row: ModelVersion
    bundle: ModelBundle


def feature_sources(bundle: ModelBundle) -> dict[str, str]:
    """Where each value of an explanation comes from."""
    fields = load_registry().fields
    if not isinstance(bundle.model, RuleBaseline):
        return {name: fields[name].provenance for name in bundle.features}
    limit = f"rule: {RULES['large_amount']} ({bundle.model.amount_threshold:,.0f}), only TRANSFER and CASH_OUT"
    sources = {"large_amount": limit}
    if bundle.model.use_balance:
        sources["takes_whole_balance"] = f"rule: {RULES['takes_whole_balance']}, only TRANSFER and CASH_OUT"
    return {**sources, "amount": f"{fields['amount'].provenance}; orders cases with equally many rules"}


def register(session: Session, name: str, version: str, root: Path, user_id: int) -> tuple[LoadedModel, bool]:
    """Add one version to the database. Returns (model, True if it is new)."""
    if name not in MODEL_NAMES:
        raise ModelRegistryError(f"unknown model {name!r}")
    bundle, metadata = load_model(name, version, root)
    known = session.scalar(sa.select(ModelVersion).filter_by(name=name, version=metadata["version"]))
    if known is not None:
        return load(known, root), False
    calibration = metadata["calibration"]
    row = ModelVersion(
        name=name,
        version=metadata["version"],
        sha256=metadata["sha256"],
        is_demo=metadata["version"].startswith(DEMO_PREFIX),
        calibration=calibration and calibration["method"],
        registry_version=metadata["feature_registry"]["version"],
        registry_sha256=metadata["feature_registry"]["sha256"],
        feature_sources=feature_sources(bundle),
        training_steps=metadata["training_steps"],
        registered_by=user_id,
    )
    session.add(row)
    session.flush()
    return LoadedModel(row, bundle), True


def load(row: ModelVersion, root: Path) -> LoadedModel:
    bundle, metadata = load_model(row.name, row.version, root)
    if metadata["sha256"] != row.sha256:
        raise ModelRegistryError(f"{row.name} {row.version} is not the file that was registered in this database")
    return LoadedModel(row, bundle)


def active_policy(session: Session) -> Policy | None:
    return session.scalar(sa.select(Policy).order_by(Policy.version.desc()).limit(1))


def active_versions(session: Session) -> list[ModelVersion]:
    """The newest version of every model, and the one the active policy uses."""
    newest = sa.select(sa.func.max(ModelVersion.id)).group_by(ModelVersion.name)
    policy = active_policy(session)
    wanted = ModelVersion.id.in_(newest)
    if policy is not None:
        wanted = wanted | (ModelVersion.id == policy.model_version_id)
    return list(session.scalars(sa.select(ModelVersion).where(wanted).order_by(ModelVersion.id)))
