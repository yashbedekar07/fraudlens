# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Project proposal v1.1 (`docs/proposal.md`) and Word copy.
- `.gitignore`, `.github/CODEOWNERS`.
- Repository skeleton: `src/fraudlens` package, `pyproject.toml`, requirements, `Makefile` and `make.ps1`, smoke test, `data/README.md`.
- Synthetic PaySim fixture generator and Parquet conversion scripts.
- README, PROGRESS and CHANGELOG.
- PaySim download, checksums and EDA report (`docs/eda.md`).
- Temporal split by step (`configs/splits.yaml`, `docs/split.md`).
- Feature registry and leakage-safe builder (`configs/feature_registry.yaml`, `docs/features.md`).
- Leakage tests, including a Hypothesis property test.
- WSL setup steps in the README.

### Changed
- Design: public repository, WSL instead of Docker, Streamlit instead of React (see `docs/proposal.md`).
