#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

export PYTHONIOENCODING="utf-8"
if [[ ! -x ".venv/bin/python" ]]; then
  python3.12 -m venv .venv || python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt setuptools==84.2.1
.venv/bin/pip install --no-deps --no-build-isolation -e .
.venv/bin/python scripts/lint_dbt_contracts.py
.venv/bin/ruff check .
.venv/bin/pytest -m "not live" -v
.venv/bin/python scripts/benchmark_e2e.py
