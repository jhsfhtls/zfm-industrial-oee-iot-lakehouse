"""Phase 03 tests: Dual public-data adapter, fluvial safety stock, Suframa PIN/PPB, and dbt."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from zfm_industrial_oee.domain import compute_fluvial_safety_stock, evaluate_suframa_pin_ppb
from zfm_industrial_oee.edge import EdgeOutboxStore
from zfm_industrial_oee.gateways import PublicDataGatewayAdapter
from zfm_industrial_oee.ingestion import BronzeParquetIngestor
from zfm_industrial_oee.simulator import IndustrialTelemetrySimulator

REPO_ROOT = Path(__file__).resolve().parent.parent
DBT_PROJECT_DIR = REPO_ROOT / "dbt_project"


def test_public_data_gateway_dual_offline_and_parquet_override(tmp_path: Path) -> None:
    """Verify transparent offline CSV fallback and local Parquet gateway override."""
    offline = PublicDataGatewayAdapter(gateway_root=tmp_path / "missing_gw")
    sources = {s.dataset: s for s in offline.describe_sources()}
    assert all(s.source_mode == "offline_reference_seed42" for s in sources.values())
    assert len(offline.load_river_levels()) >= 10
    assert len(offline.load_aneel_tariffs()) == 8
    assert len(offline.load_suframa_pin_ledger()) == 6

    gw_silver = tmp_path / "public-data-gateway" / "data" / "silver"
    gw_silver.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table({"station_code": ["14990000"], "river_name": ["Rio Negro"], "level_meters": [13.5]}),
        gw_silver / "ana_river_levels.parquet",
        compression="zstd",
    )
    dual = PublicDataGatewayAdapter(gateway_root=tmp_path / "public-data-gateway")
    dual_sources = {s.dataset: s for s in dual.describe_sources()}
    assert dual_sources["ana_river_levels"].source_mode == "public_data_gateway"
    assert dual_sources["aneel_tariffs"].source_mode == "offline_reference_seed42"
    assert dual.load_river_levels()[0]["level_meters"] == 13.5


def test_fluvial_safety_stock_normal_vs_drought() -> None:
    """Verify drought-adjusted lead time shifts SKU_PIM_PCB_A1 into LINE_STARVATION_RISK."""
    normal = compute_fluvial_safety_stock(
        daily_avg=4800.0, daily_stddev=420.0, manaus_river_level_m=26.85, warehouse_stock_units=120000
    )
    assert normal.regime == "CHEIA_NORMAL" and normal.drought_adjusted_lead_time_days == 16
    assert normal.risk_status == "SAFE"

    critical = compute_fluvial_safety_stock(
        daily_avg=4800.0, daily_stddev=420.0, manaus_river_level_m=15.40, warehouse_stock_units=120000
    )
    assert critical.regime == "ESTIAGEM_CRITICA" and critical.drought_adjusted_lead_time_days == 38

    severe = compute_fluvial_safety_stock(
        daily_avg=4800.0, daily_stddev=420.0, manaus_river_level_m=13.10, warehouse_stock_units=120000
    )
    assert severe.regime == "ESTIAGEM_SEVERA" and severe.drought_adjusted_lead_time_days == 46
    assert severe.ss_dynamic_units > normal.ss_dynamic_units
    assert severe.rop_units > 120000
    assert severe.risk_status == "LINE_STARVATION_RISK"


def test_suframa_pin_120d_ppb_and_scrap_decimal_rules() -> None:
    """Verify 120-day PIN deadlines, DECIMAL(18,4) clawback +30%, PPB stages, and scrap."""
    as_of = date(2026, 12, 1)
    ok = evaluate_suframa_pin_ppb(
        nfe_issue_date=date(2026, 9, 10), as_of_date=as_of, pin_status="PIN_INTERNADO",
        icms_exempt_brl="42000.0000", ipi_exempt_brl="18000.0000", pis_cofins_exempt_brl="12950.0000",
        observed_ppb_stages={"SMT_MOUNTED", "WAVE_SOLDERED"}, required_ppb_stages={"SMT_MOUNTED", "WAVE_SOLDERED"},
        scrap_qty=8, consumed_bom_qty=1000, max_scrap_tolerance_ratio="0.0150",
    )
    assert ok.pin_risk_status == "INTERNADO_OK" and ok.tax_clawback_exposure_brl == Decimal("0.0000")
    assert ok.ppb_stage_verified is True and ok.scrap_tolerance_ok is True

    expired = evaluate_suframa_pin_ppb(
        nfe_issue_date=date(2026, 7, 15), as_of_date=as_of, pin_status="AGUARDANDO_VISTORIA",
        icms_exempt_brl="64000.0000", ipi_exempt_brl="25600.0000", pis_cofins_exempt_brl="19680.0000",
        observed_ppb_stages={"SMT_MOUNTED"}, required_ppb_stages={"SMT_MOUNTED", "WAVE_SOLDERED"},
        scrap_qty=45, consumed_bom_qty=1000, max_scrap_tolerance_ratio="0.0150",
    )
    assert expired.days_remaining_120d == -19
    assert expired.pin_risk_status == "EXPIRED_GLOSA_RISK"
    assert expired.tax_clawback_exposure_brl == Decimal("142064.0000")
    assert expired.ppb_stage_verified is False
    assert expired.scrap_tolerance_ok is False


def test_dbt_zfm_triad_marts_e2e(tmp_path: Path) -> None:
    """Verify fct_fluvial_safety_stock and fct_zfm_pin_ppb_compliance in dbt build."""
    frames = IndustrialTelemetrySimulator(seed=42).generate_shift_telemetry(frames_per_device=60)
    outbox = EdgeOutboxStore(tmp_path / "outbox.sqlite")
    outbox.enqueue_batch(frames, batch_id="phase03_e2e")
    bronze_dir = tmp_path / "bronze"
    BronzeParquetIngestor(outbox, bronze_dir, tmp_path / "quarantine").flush_pending(batch_label="p3")

    duckdb_path = tmp_path / "zfm_triad.duckdb"
    dbt_exe = Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt")
    dbt_vars = json.dumps({"bronze_dir": bronze_dir.as_posix(), "reference_dir": (REPO_ROOT / "data" / "reference").as_posix()})
    env = {**os.environ, "ZIO_DUCKDB_PATH": str(duckdb_path), "PYTHONIOENCODING": "utf-8"}

    proc = subprocess.run(
        [str(dbt_exe), "build", "--project-dir", str(DBT_PROJECT_DIR), "--profiles-dir", str(DBT_PROJECT_DIR), "--vars", dbt_vars],
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, f"dbt build failed:\n{proc.stdout}\n{proc.stderr}"

    conn = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        fluvial = {
            r[0]: r for r in conn.execute(
                "SELECT bom_sku, drought_adjusted_lead_time_days, fluvial_risk_status FROM fct_fluvial_safety_stock"
            ).fetchall()
        }
        assert fluvial["SKU_PIM_PCB_A1"][1] == 46 and fluvial["SKU_PIM_PCB_A1"][2] == "LINE_STARVATION_RISK"
        assert fluvial["SKU_PIM_HOUSING_B2"][2] == "CRITICAL_STARVATION_RISK"
        assert fluvial["SKU_PIM_MOD_C3"][2] == "SAFE"

        pin_rows = conn.execute(
            "SELECT nfe_access_key, bom_sku, pin_risk_status, ppb_stage_verified, scrap_tolerance_ok, tax_clawback_exposure_brl "
            "FROM fct_zfm_pin_ppb_compliance"
        ).fetchall()
        assert len(pin_rows) == 6
        statuses = {r[2] for r in pin_rows}
        assert {"INTERNADO_OK", "WARN_LT_30D", "CRITICAL_LT_15D", "EXPIRED_GLOSA_RISK"}.issubset(statuses)
        assert all(isinstance(r[5], Decimal) for r in pin_rows)

        by_key = {r[0]: r for r in pin_rows}
        assert by_key["35260899000600015500100000100610000100610006"][3] is False  # unmounted PPB stage
        assert by_key["35261199000500015500100000100510000100510005"][4] is False  # excess scrap
    finally:
        conn.close()
