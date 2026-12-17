# FraudLens developer commands. On Windows without make, use: .\make.ps1 <target>

ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else
  PY := .venv/bin/python
endif
PYTHON ?= python

.PHONY: help setup test lint

help:
	@echo "make setup  - create .venv and install requirements-dev.txt"
	@echo "make test   - run pytest"
	@echo "make lint   - ruff check + ruff format --check (same as CI)"

setup:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
