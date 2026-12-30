"""Smoke test: the package and its subpackages import."""

import importlib


def test_import_fraudlens():
    import fraudlens

    assert fraudlens.__version__


def test_subpackages_import():
    for name in ("data", "features", "models", "eval", "db", "services", "llm"):
        importlib.import_module(f"fraudlens.{name}")
