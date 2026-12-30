"""Local settings from `.env` (see `.env.example`). Real environment variables win over the file."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"
DATABASE_KEY = "FRAUDLENS_DATABASE_URL"  # pragma: allowlist secret
SECRET_KEY = "FRAUDLENS_ID_SECRET"  # pragma: allowlist secret


def default_database_path() -> Path:
    """In the home folder: SQLite is far slower on /mnt/d, and the file must not end up in the repository."""
    return Path.home() / ".local" / "share" / "fraudlens" / "fraudlens.db"


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)  # can hold a password when it points to PostgreSQL
    id_secret: str = field(repr=False)


def load_settings(env_file: Path = ENV_FILE, environ: Mapping[str, str] | None = None) -> Settings:
    values = {**dotenv_values(env_file), **(os.environ if environ is None else environ)}
    url = (values.get(DATABASE_KEY) or "").strip() or f"sqlite:///{default_database_path().as_posix()}"
    return Settings(database_url=url, id_secret=(values.get(SECRET_KEY) or "").strip())
