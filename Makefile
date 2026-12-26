# FraudLens developer commands. On Windows without make, use: .\make.ps1 <target>

ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else
  PY := .venv/bin/python
endif
PYTHON ?= python

.PHONY: help setup test lint data split fixture

help:
	@echo "make setup    - create .venv and install requirements-dev.txt"
	@echo "make test     - run pytest (synthetic fixture only)"
	@echo "make lint     - ruff check + ruff format --check (same as CI)"
	@echo "make data     - download PaySim from Kaggle, verify checksums, write data/processed/paysim.parquet"
	@echo "make split    - split data/processed/paysim.parquet by step into train/calibration/test/later (configs/splits.yaml)"
	@echo "make fixture  - regenerate tests/fixtures/paysim_fixture.csv (no Kaggle needed)"

setup:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

data:
	PATH="$(dir $(PY)):$$PATH" bash data/download.sh
	$(PY) scripts/convert_parquet.py

split:
	$(PY) -m fraudlens.data.split

fixture:
	$(PY) scripts/make_fixture.py
