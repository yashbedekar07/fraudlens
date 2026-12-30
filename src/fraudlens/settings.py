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
ARTIFACTS_KEY = "FRAUDLENS_ARTIFACTS_DIR"
ONLINE_KEY = "FRAUDLENS_ONLINE"


def default_database_path() -> Path:
    """In the home folder: SQLite is far slower on /mnt/d, and the file must not end up in the repository."""
    return Path.home() / ".local" / "share" / "fraudlens" / "fraudlens.db"


class SettingsError(ValueError):
    """A wrong value in `.env`. The message is written for the user."""


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)  # can hold a password when it points to PostgreSQL
    id_secret: str = field(repr=False)
    llm_provider: str = "none"  # none, ollama or groq
    llm_model: str = ""
    llm_host: str = "http://127.0.0.1:11434"
    llm_timeout_s: float = 60.0
    groq_api_key: str = field(default="", repr=False)
    artifacts_dir: Path | None = None  # folder with the model registries; None: artifacts/ in the repository
    online: bool = False  # the public demo, whose database is made again at every start


def load_settings(env_file: Path = ENV_FILE, environ: Mapping[str, str] | None = None) -> Settings:
    values = {**dotenv_values(env_file), **(os.environ if environ is None else environ)}
    url = (values.get(DATABASE_KEY) or "").strip() or f"sqlite:///{default_database_path().as_posix()}"

    def text(key: str, default: str = "") -> str:
        return (values.get(key) or "").strip() or default

    try:
        timeout = float(text("LLM_TIMEOUT_S", "60"))
    except ValueError:
        raise SettingsError("LLM_TIMEOUT_S in `.env` must be a number of seconds.") from None
    return Settings(
        database_url=url,
        id_secret=text(SECRET_KEY),
        llm_provider=text("LLM_PROVIDER", "none").lower(),
        llm_model=text("LLM_MODEL"),
        llm_host=text("LLM_HOST", "http://127.0.0.1:11434"),
        llm_timeout_s=timeout,
        groq_api_key=text("GROQ_API_KEY"),
        artifacts_dir=Path(text(ARTIFACTS_KEY)) if text(ARTIFACTS_KEY) else None,
        online=text(ONLINE_KEY) == "1",
    )
