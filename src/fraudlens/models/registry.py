"""File-based model registry (P2.8, issue #16).

    artifacts/registry/<model>/<version>/model.joblib     the fitted model and its calibrator
    artifacts/registry/<model>/<version>/metadata.json    SHA-256, features, split, metrics, time, git commit

Versions are never overwritten. Loading checks the SHA-256 before the file is opened and fails if it differs, and
fails if the feature registry has changed since training. The hash shows that a file was changed or damaged; it
does not make files from strangers safe, so only load models you trained yourself.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import yaml

from fraudlens.data.split import SplitConfig
from fraudlens.features.builder import DEFAULT_REGISTRY, load_registry
from fraudlens.models.base import ESTIMATE_NAME
from fraudlens.models.calibration import RiskCalibrator

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = REPO_ROOT / "artifacts" / "registry"
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*", re.IGNORECASE)


class ModelRegistryError(RuntimeError):
    """A model could not be saved or loaded safely."""


@dataclass(frozen=True)
class ModelBundle:
    """Everything needed to score a transaction. `model` has raw_score(X), or score(df) for the rule baseline."""

    name: str
    features: tuple[str, ...]
    model: object
    calibrator: RiskCalibrator | None = None

    def raw_score(self, X: pd.DataFrame) -> np.ndarray:
        score = getattr(self.model, "raw_score", None) or self.model.score
        return score(X[list(self.features)])

    def simulated_risk_estimate(self, X: pd.DataFrame) -> np.ndarray:
        if self.calibrator is None:
            raise ModelRegistryError(f"{self.name} has no calibrator, so it has a rank but no {ESTIMATE_NAME}")
        return self.calibrator.estimate(self.raw_score(X))


def feature_registry_info(path: Path = DEFAULT_REGISTRY) -> dict[str, object]:
    """Version and hash. Line endings are ignored, so Windows and Linux checkouts agree."""
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    return {"version": yaml.safe_load(text)["version"], "sha256": hashlib.sha256(text.encode()).hexdigest()}


def current_commit(repo: Path = REPO_ROOT) -> str:
    """The checked-out commit, read from .git directly (git itself runs on Windows only in this project)."""
    git = repo / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head
        ref = head.removeprefix("ref: ")
        if (git / ref).exists():
            return (git / ref).read_text(encoding="utf-8").strip()
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split(" ")[0]
    except OSError:
        pass
    return "unknown"


def new_version(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def _folder(root: Path, name: str, version: str) -> Path:
    for part in (name, version):
        if not NAME.fullmatch(part) or ".." in part:
            raise ModelRegistryError(f"invalid model name or version {part!r}")
    return Path(root) / name / version


def save_model(
    bundle: ModelBundle,
    *,
    version: str,
    split: SplitConfig,
    training_steps: tuple[int, int],
    metrics: dict,
    root: Path = DEFAULT_ROOT,
) -> Path:
    """Write one version. Refuses features the feature registry does not allow, such as leaky ones."""
    load_registry().require_model_features(bundle.features)
    folder = _folder(root, bundle.name, version)
    if folder.exists():
        raise ModelRegistryError(f"{folder} already exists; versions are never overwritten")
    buffer = io.BytesIO()
    joblib.dump(bundle, buffer)
    content = buffer.getvalue()
    metadata = {
        "model": bundle.name,
        "version": version,
        "model_file": "model.joblib",
        "sha256": hashlib.sha256(content).hexdigest(),
        "features": list(bundle.features),
        "feature_registry": feature_registry_info(),
        "split": asdict(split),
        "training_steps": list(training_steps),
        "calibration": None
        if bundle.calibrator is None
        else {"method": bundle.calibrator.method, "steps": list(bundle.calibrator.steps)},
        "output_name": ESTIMATE_NAME,
        "metrics": metrics,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": current_commit(),
    }
    text = json.dumps(metadata, indent=2, allow_nan=False)
    folder.mkdir(parents=True)
    (folder / "model.joblib").write_bytes(content)
    (folder / "metadata.json").write_text(text, encoding="utf-8")  # last, so a half-written version cannot load
    return folder


def list_versions(name: str, root: Path = DEFAULT_ROOT) -> list[str]:
    """Complete versions, oldest first."""
    return sorted(p.parent.name for p in _folder(root, name, "x").parent.glob("*/metadata.json"))


def load_model(name: str, version: str = "latest", root: Path = DEFAULT_ROOT) -> tuple[ModelBundle, dict]:
    if version == "latest":
        versions = list_versions(name, root)
        if not versions:
            raise ModelRegistryError(f"no version of {name!r} in {root}; run `make evaluate`")
        version = versions[-1]
    folder = _folder(root, name, version)
    try:
        metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        content = (folder / "model.joblib").read_bytes()
        expected = metadata["sha256"]
    except (OSError, KeyError, json.JSONDecodeError) as e:
        raise ModelRegistryError(f"{name} {version} is missing or incomplete: {e!r}") from e
    if hashlib.sha256(content).hexdigest() != expected:
        raise ModelRegistryError(f"{name} {version}: SHA-256 does not match; the model file was changed or damaged")
    if metadata["feature_registry"]["sha256"] != feature_registry_info()["sha256"]:
        raise ModelRegistryError(f"{name} {version} was trained with a different feature registry; retrain it")
    return joblib.load(io.BytesIO(content)), metadata
