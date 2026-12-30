"""The public demo: synthetic data, demo models, no language model, and a new database at every start.

The passwords come from the secrets of the hosting service. Nothing is written into the repository folder.
"""

from __future__ import annotations

import secrets
import tempfile
from collections.abc import Mapping
from pathlib import Path

from seed_demo import USERS, seed

from fraudlens.services.access import MIN_PASSWORD_LENGTH
from fraudlens.settings import ARTIFACTS_KEY, DATABASE_KEY, ONLINE_KEY, SECRET_KEY


class OnlineSetupError(ValueError):
    """The secrets are not complete. The message names the user, never a password."""


def check_passwords(values: object) -> dict[str, str]:
    found = dict(values) if isinstance(values, Mapping) else {}
    missing = [name for name in USERS if not isinstance(found.get(name), str) or not found[name].strip()]
    if missing:
        raise OnlineSetupError(f"The secrets have no password for: {', '.join(missing)}.")
    short = [name for name in USERS if len(found[name]) < MIN_PASSWORD_LENGTH]
    if short:
        raise OnlineSetupError(f"These passwords need at least {MIN_PASSWORD_LENGTH} characters: {', '.join(short)}.")
    return {name: found[name] for name in USERS}


def build(passwords: Mapping[str, str]) -> dict[str, str]:
    """Make the demo in a new temporary folder. Returns the settings that point to it."""
    folder = Path(tempfile.mkdtemp(prefix="fraudlens-online-"))
    url = f"sqlite:///{(folder / 'app.db').as_posix()}"
    key = secrets.token_urlsafe(48)  # the database never outlives this start, so nobody has to keep the key
    artifacts = folder / "artifacts"
    seed(url, key, None, passwords=passwords, demo_root=artifacts / "demo_registry")
    return {DATABASE_KEY: url, SECRET_KEY: key, ARTIFACTS_KEY: str(artifacts), ONLINE_KEY: "1", "LLM_PROVIDER": "none"}
