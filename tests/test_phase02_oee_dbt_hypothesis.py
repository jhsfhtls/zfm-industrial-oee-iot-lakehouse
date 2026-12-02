"""Phase 02 tests: Hypothesis ISO 22400 invariants, DECIMAL(18,4), and dbt-duckdb E2E."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from zfm_industrial_oee.domain import (
    compute_energy_cost_brl,
    compute_mtbf_mttr,
    compute_shift_oee,
    to_decimal_18_4,
)
from zfm_industrial_oee.edge import EdgeOutboxStore
from zfm_industrial_oee.ingestion import BronzeParquetIngestor
from zfm_industrial_oee.simulator import IndustrialTelemetrySimulator

REPO_ROOT = Path(__file__).resolve().parent.parent
DBT_PROJECT_DIR = REPO_ROOT / "dbt_project"


@settings(max_examples=150)
@given(
    planned_down=st.integers(min_value=0, max_value=7200),
    operating=st.integers(min_value=1, max_value=28800),
    unplanned_down=st.integers(min_value=0, max_value=7200),
    comm_loss=st.integers(min_value=0, max_value=3600),
    good=st.integers(min_value=1, max_value=5000),
    scrap=st.integers(min_value=0, max_value=500),
    rework=st.integers(min_value=0, max_value=500),
    cycle=st.floats(min_value=0.5, max_value=60.0, allow_nan=False, allow_infinity=False),
)
def test_iso22400_oee_algebraic_identity_hypothesis(
    planned_down: int,
    operating: int,
    unplanned_down: int,
    comm_loss: int,
    good: int,
    scrap: int,
    rework: int,
    cycle: float,
) -> None:
    """Prove OEE == A * P_raw * Q == (Good * Ideal_Cycle) / PBT within 1e-6."""
    m = compute_shift_oee(
        planned_down_sec=planned_down,
        operating_sec=operating,
        unplanned_down_sec=unplanned_down,
        comm_loss_unaccounted_sec=comm_loss,
        good_count=good,
        scrap_count=scrap,
        rework_count=rework,
        ideal_cycle_time_sec=cycle,
    )
    assert m.availability is not None and 0.0 <= m.availability <= 1.0
    assert m.quality is not None and 0.0 <= m.quality <= 1.0
    assert m.performance_raw is not None and m.performance_capped_100 is not None
    assert m.performance_capped_100 <= 1.0
    assert m.dq_speed_anomaly is (m.performance_raw > 1.0)
    assert m.oee_raw is not None
    expected_oee = (good * cycle) / m.planned_busy_sec
    assert abs(m.oee_raw - expected_oee) <= 1e-6


def test_iso22400_edge_cases_and_dq_speed_anomaly() -> None:
    """Verify NULL-safe PBT==0, DQ_SPEED_ANOMALY transparency, and MTBF/MTTR."""
    zero_pbt = compute_shift_oee(
        planned_down_sec=28800, operating_sec=0, unplanned_down_sec=0, comm_loss_unaccounted_sec=0,
        good_count=0, scrap_count=0, rework_count=0, ideal_cycle_time_sec=4.5,
    )
    assert zero_pbt.availability is None and zero_pbt.oee_raw is None and zero_pbt.dq_speed_anomaly is False

    speed_anom = compute_shift_oee(
        planned_down_sec=1800, operating_sec=100, unplanned_down_sec=0, comm_loss_unaccounted_sec=0,
        good_count=40, scrap_count=0, rework_count=0, ideal_cycle_time_sec=4.5,
    )
    assert speed_anom.dq_speed_anomaly is True
    assert speed_anom.performance_raw == pytest.approx(1.8)
    assert speed_anom.performance_capped_100 == 1.0

    mtbf, mttr = compute_mtbf_mttr(operating_sec=12000, repair_sec=600, failure_count=3)
    assert mtbf == pytest.approx(4000.0) and mttr == pytest.approx(200.0)
    assert compute_mtbf_mttr(operating_sec=12000, repair_sec=0, failure_count=0) == (None, None)


def test_decimal_18_4_zero_float_and_round_half_even() -> None:
    """Enforce zero binary float coercion and ROUND_HALF_EVEN in DECIMAL(18,4)."""
    with pytest.raises(TypeError):
        to_decimal_18_4(1.425)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        to_decimal_18_4(True)  # type: ignore[arg-type]

    assert to_decimal_18_4("2.00005") == Decimal("2.0000")
    assert to_decimal_18_4("2.00015") == Decimal("2.0002")

    total, per_unit = compute_energy_cost_brl("10.0000", "1.4250", good_count=100)
    assert total == Decimal("14.2500") and per_unit == Decimal("0.1425")
    assert compute_energy_cost_brl("5.0000", "0.6840", good_count=0) == (Decimal("3.4200"), None)


def test_dbt_duckdb_medallion_build_e2e(tmp_path: Path) -> None:
    """Run full Bronze -> Silver -> Gold dbt build on synthetic seed=42 telemetry."""
    frames = IndustrialTelemetrySimulator(seed=42).generate_shift_telemetry(frames_per_device=150)
    outbox = EdgeOutboxStore(tmp_path / "outbox.sqlite")
    outbox.enqueue_batch(frames, batch_id="phase02_e2e")
    bronze_dir = tmp_path / "bronze"
    BronzeParquetIngestor(outbox, bronze_dir, tmp_path / "quarantine").flush_pending(batch_label="e2e")

    duckdb_path = tmp_path / "zfm_oee.duckdb"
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
        oee_rows = conn.execute(
            "SELECT workcenter_id, comm_loss_unaccounted_sec, availability, performance_raw, quality, oee_raw, energy_cost_brl "
            "FROM fct_oee_shift_iso22400 ORDER BY workcenter_id"
        ).fetchall()
        assert len(oee_rows) == 4
        by_wc = {r[0]: r for r in oee_rows}
        assert by_wc["SMT_01"][1] > 0  # NDEATH + 240s gap recorded as COMM_LOSS_UNACCOUNTED
        assert all(isinstance(r[6], Decimal) for r in oee_rows)

        col_types = {r[0]: r[1] for r in conn.execute("DESCRIBE fct_oee_shift_iso22400").fetchall()}
        assert col_types["energy_cost_brl"] == "DECIMAL(18,4)"

        mtbf_rows = conn.execute(
            "SELECT workcenter_id, failure_count, mtbf_sec, mttr_sec FROM fct_machine_downtime_mtbf"
        ).fetchall()
        assert len(mtbf_rows) == 4
        assert all(r[1] >= 1 and r[2] > 0 and r[3] > 0 for r in mtbf_rows)
    finally:
        conn.close()
