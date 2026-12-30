# FraudLens developer commands. On Windows without make, use: .\make.ps1 <target>

ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else ifdef VIRTUAL_ENV
  PY := python
else ifneq ($(wildcard $(HOME)/.venvs/fraudlens/bin/python),)
  PY := $(HOME)/.venvs/fraudlens/bin/python
else
  PY := .venv/bin/python
endif
PYTHON ?= python

.PHONY: help setup test lint data split evaluate fixture seed-demo seed-demo-real app

help:
	@echo "make setup    - create .venv and install requirements-dev.txt"
	@echo "make test     - run pytest (synthetic fixture only)"
	@echo "make lint     - ruff check + ruff format --check (same as CI)"
	@echo "make data     - download PaySim from Kaggle, verify checksums, write data/processed/paysim.parquet"
	@echo "make split    - split data/processed/paysim.parquet by step into train/calibration/test/later (configs/splits.yaml)"
	@echo "make evaluate - train, calibrate and test the frozen models, write docs/evaluation_report.md (about 5 minutes)"
	@echo "make fixture  - regenerate tests/fixtures/paysim_fixture.csv (no Kaggle needed)"
	@echo "make seed-demo      - demo database with synthetic data and demo models (RESET=1 to start again)"
	@echo "make seed-demo-real - the same with one day of real later-period rows; needs PaySim and make evaluate"
	@echo "make app            - start the app on http://localhost:8501 (after make seed-demo)"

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

evaluate:
	$(PY) scripts/evaluate.py

fixture:
	$(PY) scripts/make_fixture.py

seed-demo:
	$(PY) scripts/seed_demo.py $(if $(RESET),--reset)

seed-demo-real:
	$(PY) scripts/seed_demo.py --real $(if $(RESET),--reset)

app:
	$(PY) -m streamlit run src/fraudlens/ui/app.py --server.address localhost
