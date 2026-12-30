"""Shared test helpers."""

from __future__ import annotations

import os

import pytest


def _parquet_available() -> bool:
    try:
        import pyarrow.parquet  # noqa: F401
    except ImportError:
        return False
    return True


# Windows Application Control can block pyarrow's Parquet DLL on a dev machine. Skip there, never in CI
# (GitHub Actions sets CI=true, so a broken Parquet engine fails the build instead of hiding).
requires_parquet = pytest.mark.skipif(
    not _parquet_available() and not os.environ.get("CI"),
    reason="pyarrow.parquet cannot load on this machine (blocked DLL?); CI always runs this test",
)
