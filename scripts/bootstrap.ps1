$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    $env:PYTHONIOENCODING = "utf-8"
    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        py -3.12 -m venv .venv
    }
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\pip.exe install -r requirements-dev.txt setuptools==84.2.1
    .\.venv\Scripts\pip.exe install --no-deps --no-build-isolation -e .
    .\.venv\Scripts\python.exe scripts/lint_dbt_contracts.py
    .\.venv\Scripts\ruff.exe check .
    .\.venv\Scripts\pytest.exe -m "not live" -v
    .\.venv\Scripts\python.exe scripts/benchmark_e2e.py
} finally {
    Pop-Location
}
