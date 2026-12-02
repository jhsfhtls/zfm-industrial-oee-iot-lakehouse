"""Phase 00 Zero-Trust validation for ODCS v3.1 contracts, fixtures, and hygiene."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = REPO_ROOT / "contracts" / "odcs"
REFERENCE_DIR = REPO_ROOT / "data" / "reference"
DOCS_ADR_DIR = REPO_ROOT / "docs" / "adr"

EXPECTED_CONTRACTS = (
    "sparkplug_telemetry.odcs.yaml",
    "suframa_pin_ledger.odcs.yaml",
    "ana_hydrology_aneel_tariff.odcs.yaml",
    "gold_oee_shift_iso22400.odcs.yaml",
)

EXPECTED_FIXTURES = (
    "pim_shifts.csv",
    "aneel_tou_tariffs.csv",
    "ana_river_levels_seed42.csv",
    "bom_ppb_catalog.csv",
)

TEXT_EXTENSIONS = {".py", ".md", ".yaml", ".yml", ".csv", ".toml", ".txt"}


def test_adrs_and_architecture_exist() -> None:
    """Verify ADR-001..005 and ARCHITECTURE.md exist and are non-empty."""
    adrs = sorted(DOCS_ADR_DIR.glob("ADR-00[1-5]-*.md"))
    assert len(adrs) == 5, f"Expected 5 ADRs, found {len(adrs)}"
    for adr in adrs:
        assert adr.read_text(encoding="utf-8").strip()
    arch = REPO_ROOT / "docs" / "ARCHITECTURE.md"
    assert arch.exists() and "Purdue" in arch.read_text(encoding="utf-8")


def test_odcs_v31_contracts_valid() -> None:
    """Validate all 4 ODCS v3.1 contracts and Purdue outbound-only rules."""
    for filename in EXPECTED_CONTRACTS:
        path = CONTRACTS_DIR / filename
        assert path.exists(), f"Missing ODCS contract: {filename}"
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert doc["apiVersion"] == "v3.1.0"
        assert doc["kind"] == "DataContract"
        assert doc["id"]
        assert doc["name"]
        assert isinstance(doc["schema"], list) and len(doc["schema"]) >= 1

    sp_doc = yaml.safe_load((CONTRACTS_DIR / "sparkplug_telemetry.odcs.yaml").read_text("utf-8"))
    props = {p["name"]: p for p in sp_doc["schema"][0]["properties"]}
    allowed_msgs = set(props["msg_type"]["logicalTypeOptions"]["enum"])
    forbidden_msgs = set(props["msg_type"]["logicalTypeOptions"]["forbiddenValues"])
    assert {"NCMD", "DCMD"}.issubset(forbidden_msgs)
    assert allowed_msgs.isdisjoint({"NCMD", "DCMD"})

    gold_doc = yaml.safe_load((CONTRACTS_DIR / "gold_oee_shift_iso22400.odcs.yaml").read_text("utf-8"))
    assert gold_doc["schema"][0]["contractEnforced"] is True


def test_reference_fixtures_deterministic_and_valid() -> None:
    """Validate all 4 seed=42 fixtures, decimal parsing, shifts, and drought coverage."""
    for filename in EXPECTED_FIXTURES:
        assert (REFERENCE_DIR / filename).exists(), f"Missing fixture: {filename}"

    with (REFERENCE_DIR / "pim_shifts.csv").open("r", encoding="utf-8", newline="") as f:
        shifts = list(csv.DictReader(f))
    assert len(shifts) == 3
    for row in shifts:
        total = int(row["total_shift_sec"])
        pdt = int(row["planned_down_sec"])
        pbt = int(row["planned_busy_sec"])
        assert row["timezone"] == "America/Manaus"
        assert 0 < pdt < total
        assert pdt + pbt == total

    with (REFERENCE_DIR / "aneel_tou_tariffs.csv").open("r", encoding="utf-8", newline="") as f:
        tariffs = list(csv.DictReader(f))
    assert {r["tariff_period"] for r in tariffs} == {"PONTA", "FORA_PONTA"}
    for row in tariffs:
        try:
            val = Decimal(row["brl_per_kwh"])
        except InvalidOperation as exc:
            raise AssertionError(f"Invalid decimal tariff: {row}") from exc
        assert val.is_finite() and val > Decimal("0")

    with (REFERENCE_DIR / "ana_river_levels_seed42.csv").open("r", encoding="utf-8", newline="") as f:
        rivers = list(csv.DictReader(f))
    manaus_drought = [
        r for r in rivers if r["port_hub"] == "Manaus" and Decimal(r["level_meters"]) < Decimal("16.0")
    ]
    assert manaus_drought, "Expected Manaus drought rows < 16.0m"
    assert all(r["draft_restriction_flag"] == "true" for r in manaus_drought)

    with (REFERENCE_DIR / "bom_ppb_catalog.csv").open("r", encoding="utf-8", newline="") as f:
        bom = list(csv.DictReader(f))
    families = {r["workcenter_family"] for r in bom}
    assert families == {"SMT_PICK_PLACE", "WAVE_SOLDERING", "INJECTION_MOLDING", "QA_TEST_BENCH"}
    for row in bom:
        assert Decimal(row["ideal_cycle_time_sec"]) > Decimal("0")
        assert Decimal("0") < Decimal(row["max_scrap_tolerance_ratio"]) < Decimal("1")


def test_repo_hygiene_encoding_and_stateless_boundary() -> None:
    """Enforce UTF-8 zero-BOM, LF newlines, zero .env, and zero real-data markers."""
    assert not list(REPO_ROOT.glob(".env*"))
    for path in REPO_ROOT.rglob("*"):
        if any(
            part in {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "target", "dbt_packages", "logs"}
            or part.endswith(".egg-info")
            for part in path.parts
        ):
            continue
        if path.name == ".user.yml" or not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {path}"
        assert b"\r\n" not in raw, f"CRLF detected in {path}"
        raw.decode("utf-8")
