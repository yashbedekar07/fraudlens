"""Replace account IDs with a keyed hash (HMAC-SHA256) before anything is saved.

The same account always gets the same hash, so its transactions can still be linked. Without the key nobody can
test guesses: PaySim IDs are short numbers, and a hash without a key could be reversed by trying them all.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterable

from fraudlens.db.schema import HASH_LENGTH

MIN_KEY_LENGTH = 32


class SecretError(ValueError):
    """The key for the account ID hash is missing, too short, or not the one this database was created with."""


class Pseudonymizer:
    def __init__(self, secret: str) -> None:
        if len(secret) < MIN_KEY_LENGTH:
            raise SecretError(f"FRAUDLENS_ID_SECRET must have at least {MIN_KEY_LENGTH} characters; see .env.example")
        self._key = secret.encode()

    def __repr__(self) -> str:
        return "Pseudonymizer(secret hidden)"

    def _digest(self, purpose: str, text: str) -> str:
        return hmac.digest(self._key, f"{purpose}:{text}".encode(), hashlib.sha256).hex()[:HASH_LENGTH]

    def account(self, account_id: str) -> str:
        return self._digest("account", account_id)

    def accounts(self, account_ids: Iterable[str]) -> list[str]:
        return [self.account(a) for a in account_ids]

    def login_name(self, typed: str) -> str:
        """Counts failed logins per typed name without saving the name."""
        return self._digest("login", typed)

    def fingerprint(self, values: tuple) -> str:
        """Identifies one transaction, to find duplicates without keeping the account IDs."""
        return self._digest("transaction", repr(values))

    def key_check(self) -> str:
        """Stored in the database, so a changed key is noticed instead of splitting every account in two."""
        return self._digest("key", "check")
