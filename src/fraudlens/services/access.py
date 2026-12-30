"""Login and permissions (P3.4).

Every function the screens may call is marked with `@service(roles...)`. The mark reads the user from the database
again on every call and checks the role before the function runs, so a hidden button is never the only protection.
Failed writes and refused calls are written to the audit log.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic.util import CommandError
from sqlalchemy.orm import Session

from fraudlens.db.engine import Database
from fraudlens.db.schema import ROLES, AppState, AuditEntry, User, utc_now
from fraudlens.ingest.pseudonyms import Pseudonymizer, SecretError
from fraudlens.models.registry import DEFAULT_ROOT
from fraudlens.settings import Settings

log = logging.getLogger("fraudlens.services")

INVESTIGATOR, SUPERVISOR, ANALYST, AUDITOR = ROLES
SCRYPT = {"n": 2**14, "r": 8, "p": 5}  # OWASP setting for 16 MB
MIN_PASSWORD_LENGTH = 12
MAX_FAILED_LOGINS = 5  # wrong passwords in a row, then the account waits
LOGIN_WAIT = timedelta(minutes=15)
REGISTRY_KEY = "model_registry"  # in app_state: the folder below artifacts/ with this database's models


class AccessDenied(PermissionError):
    """This user may not do this."""


class LoginFailed(PermissionError):
    """Wrong username or password, or too many attempts. The message never says which."""


class NotReady(RuntimeError):
    """The app cannot start yet. The message is written for the user."""


@dataclass(frozen=True)
class App:
    """What every service function needs."""

    db: Database
    pseudonyms: Pseudonymizer
    registry_root: Path = DEFAULT_ROOT

    @classmethod
    def from_settings(cls, settings: Settings, artifacts: Path | None = None) -> App:
        """Open an existing database. It knows whether it was made with the demo models or the real ones."""
        artifacts = artifacts or settings.artifacts_dir or DEFAULT_ROOT.parent
        db = Database(settings.database_url)
        with db.read() as session:
            folder = session.get(AppState, REGISTRY_KEY)
        return cls(db, Pseudonymizer(settings.id_secret), artifacts / (folder.value if folder else DEFAULT_ROOT.name))

    @staticmethod
    def check(settings: Settings) -> None:
        """Opening a missing SQLite file would create an empty one, so the screens look first."""
        url = sa.make_url(settings.database_url)
        if url.get_backend_name() == "sqlite" and not Path(url.database or "").is_file():
            raise NotReady("There is no database yet. Run `make seed-demo` and reload this page.")

    @classmethod
    def open(cls, settings: Settings) -> App:
        """For the screens: the newest tables, and every problem as a message a user can read."""
        try:
            app = cls.from_settings(settings)
            app.db.upgrade()  # an older demo database gets the newest tables; does nothing if it is up to date
        except SecretError as error:
            raise NotReady("The secret key in `.env` is missing or too short. Run `make seed-demo`.") from error
        except (sa.exc.SQLAlchemyError, CommandError) as error:
            raise NotReady("The database cannot be read. Run `make seed-demo RESET=1` and restart the app.") from error
        return app


@dataclass(frozen=True)
class Actor:
    """A logged-in user. The screens keep it on the server; `role` is only for display."""

    user_id: int
    username: str
    role: str


@dataclass(frozen=True)
class Context:
    """Passed to a service function after the permission check."""

    app: App
    session: Session
    user: User

    def audit(self, action: str, entity: str | None = None, entity_id: int | None = None, **details: Any) -> None:
        add_audit(self.session, self.user.id, action, entity, entity_id, **details)


@dataclass(frozen=True)
class Service:
    roles: frozenset[str]
    writes: bool


SERVICES: dict[str, Service] = {}


def add_audit(
    session: Session,
    user_id: int | None,
    action: str,
    entity: str | None = None,
    entity_id: int | None = None,
    **details: Any,
) -> None:
    session.add(AuditEntry(user_id=user_id, action=action, entity=entity, entity_id=entity_id, details=details))


def service(*roles: str, writes: bool = False) -> Callable:
    """Mark a function `f(context, ...)` as callable from the screens as `f(app, actor, ...)`."""
    if not roles or not set(roles) <= set(ROLES):
        raise ValueError(f"unknown roles {roles}")

    def decorate(function: Callable) -> Callable:
        name = function.__name__
        SERVICES[name] = Service(frozenset(roles), writes)

        @functools.wraps(function)
        def call(app: App, actor: Actor, *args: Any, **kwargs: Any) -> Any:
            user_id = actor.user_id if isinstance(actor, Actor) else None
            try:
                with app.db.write() if writes else app.db.read() as session:
                    user = session.get(User, user_id) if user_id is not None else None
                    if user is None or not user.active:
                        user_id = None if user is None else user_id
                        raise AccessDenied("log in first")
                    if user.role not in roles:
                        raise AccessDenied(f"a {user.role} may not use {name}")
                    return function(Context(app, session, user), *args, **kwargs)
            except Exception as error:
                log.warning("%s failed for user %s: %s", name, user_id, type(error).__name__)
                if writes or isinstance(error, AccessDenied):
                    with app.db.write() as session:  # the first transaction is rolled back; this one only logs
                        add_audit(session, user_id, f"{name}.failed", error=type(error).__name__)
                raise

        return call

    return decorate


def may(actor: Actor, function: Callable) -> bool:
    """Should a screen offer this service? Only for display: the service checks the role in the database again."""
    return actor.role in SERVICES[function.__name__].roles


# ----------------------------------------------------------------------------- passwords and login
def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"a password needs at least {MIN_PASSWORD_LENGTH} characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    return hmac.compare_digest(found, bytes.fromhex(digest))


@functools.cache
def _nobody() -> str:
    return hash_password(secrets.token_urlsafe(16))


def _is_locked(session: Session, name_hash: str) -> bool:
    """Too many wrong passwords since the last login? Counted in the audit log, so a restart changes nothing."""
    mine = AuditEntry.details["name_hash"].as_string() == name_hash
    last_login = sa.select(sa.func.coalesce(sa.func.max(AuditEntry.id), 0)).where(mine, AuditEntry.action == "login")
    failed = sa.select(sa.func.count(AuditEntry.id)).where(
        mine,
        AuditEntry.action == "login.failed",
        AuditEntry.id > last_login.scalar_subquery(),
        AuditEntry.at > utc_now() - LOGIN_WAIT,
    )
    return session.scalar(failed) >= MAX_FAILED_LOGINS


def login(app: App, username: str, password: str) -> Actor:
    """Five wrong passwords in a row lock a username for 15 minutes, also for the right password.

    Names that do not exist are counted and locked in the same way, so nothing shows which names are real.
    """
    name_hash = app.pseudonyms.login_name(username)
    with app.db.read() as session:
        user = session.scalar(sa.select(User).where(User.username == username))
    # Unknown users take as long as known ones, so the time does not show which names exist.
    correct = check_password(password, user.password_hash if user else _nobody())
    with app.db.write() as session:  # one writer at a time, so parallel guesses are counted one by one
        locked = _is_locked(session, name_hash)
        accepted = user is not None and user.active and correct and not locked
        action = "login" if accepted else "login.locked" if locked else "login.failed"
        # Only a keyed hash of the typed name is saved: people sometimes type their password into that field.
        add_audit(session, user.id if user else None, action, name_hash=name_hash)
    if not accepted:
        log.warning("login failed")
        raise LoginFailed("wrong username or password")
    log.info("login of user %s", user.id)
    return Actor(user.id, user.username, user.role)


def create_user(session: Session, username: str, password: str, role: str) -> User:
    """For seeding. The app has no screen for managing users."""
    user = User(username=username, password_hash=hash_password(password), role=role)
    session.add(user)
    session.flush()
    return user
