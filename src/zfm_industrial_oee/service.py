"""Unified service facade serving SDK, CLI (zio), FastAPI, and MCP (zio-mcp)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from zfm_industrial_oee.edge import EdgeOutboxStore, PurdueDmzGuard
from zfm_industrial_oee.gateways import PublicDataGatewayAdapter
from zfm_industrial_oee.ingestion import BronzeParquetIngestor
from zfm_industrial_oee.simulator import IndustrialTelemetrySimulator
from zfm_industrial_oee.sre_bridge import SreAlertDispatcher

REPO_ROOT = Path(__file__).resolve().parents[2]
DBT_PROJECT_DIR = REPO_ROOT / "dbt_project"
ALLOWED_FLUVIAL_RISKS = frozenset({"SAFE", "LINE_STARVATION_RISK", "CRITICAL_STARVATION_RISK"})
ALLOWED_PIN_RISKS = frozenset(
    {"INTERNADO_OK", "IN_WINDOW_OK", "WARN_LT_30D", "CRITICAL_LT_15D", "EXPIRED_GLOSA_RISK"}
)


def _serialize_cell(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.4f}"
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


class ZfmIndustrialOee:
    """Single source-of-truth service facade for all 4 C.O.R.E. interfaces."""

    def __init__(
        self,
        workspace_dir: Path | None = None,
        reference_dir: Path | None = None,
        gateway_root: Path | None = None,
        *,
        is_real_client_data: bool = False,
    ) -> None:
        raw_workspace = workspace_dir or (REPO_ROOT / "data")
        self._workspace_dir = PurdueDmzGuard.assert_safe_output_path(
            raw_workspace, repo_root=REPO_ROOT, is_real_client_data=is_real_client_data
        )
        self._reference_dir = (reference_dir or (REPO_ROOT / "data" / "reference")).resolve()
        self._gateway = PublicDataGatewayAdapter(
            gateway_root=gateway_root, reference_dir=self._reference_dir
        )

    @property
    def duckdb_path(self) -> Path:
        """Return path to the Gold DuckDB database file."""
        return self._workspace_dir / "gold" / "zfm_oee.duckdb"

    @property
    def bronze_dir(self) -> Path:
        """Return path to Bronze Parquet ZSTD directory."""
        return self._workspace_dir / "bronze"

    def _query_gold(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        if not self.duckdb_path.exists():
            raise FileNotFoundError(
                f"Gold DuckDB database not found at '{self.duckdb_path}'. Run ingest_and_build() first."
            )
        conn = duckdb.connect(str(self.duckdb_path), read_only=True)
        try:
            rel = conn.execute(sql, params or [])
            cols = [d[0] for d in rel.description]
            return [
                {col: _serialize_cell(val) for col, val in zip(cols, row, strict=True)}
                for row in rel.fetchall()
            ]
        finally:
            conn.close()

    def ingest_and_build(
        self,
        *,
        seed: int = 42,
        frames_per_device: int = 120,
        run_dbt: bool = True,
    ) -> dict[str, Any]:
        """Simulate telemetry, flush Edge WAL -> Bronze Parquet, and optionally run dbt build."""
        frames = IndustrialTelemetrySimulator(seed=seed, reference_dir=self._reference_dir).generate_shift_telemetry(
            frames_per_device=frames_per_device
        )
        outbox = EdgeOutboxStore(self._workspace_dir / "edge_outbox.sqlite")
        batch_res = outbox.enqueue_batch(frames, batch_id=f"ingest_seed{seed}")
        flush_res = BronzeParquetIngestor(
            outbox, self.bronze_dir, self._workspace_dir / "quarantine"
        ).flush_pending(batch_label=f"seed{seed}")

        dbt_ok = False
        if run_dbt:
            self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
            dbt_exe = Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt")
            dbt_vars = json.dumps(
                {
                    "bronze_dir": self.bronze_dir.as_posix(),
                    "reference_dir": self._reference_dir.as_posix(),
                }
            )
            env = {**os.environ, "ZIO_DUCKDB_PATH": str(self.duckdb_path), "PYTHONIOENCODING": "utf-8"}
            proc = subprocess.run(
                [
                    str(dbt_exe), "build",
                    "--project-dir", str(DBT_PROJECT_DIR),
                    "--profiles-dir", str(DBT_PROJECT_DIR),
                    "--vars", dbt_vars,
                ],
                env=env, capture_output=True, text=True, check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"dbt build failed:\n{proc.stdout}\n{proc.stderr}")
            dbt_ok = True

        return {
            "seed": seed,
            "frames_generated": len(frames),
            "outbox_inserted": batch_res.inserted_count,
            "bronze_valid_written": flush_res.valid_written,
            "bronze_quarantined": flush_res.quarantined,
            "dbt_built": dbt_ok,
            "duckdb_path": str(self.duckdb_path),
        }

    def status(self) -> dict[str, Any]:
        """Return workspace health, DuckDB availability, and gateway source modes."""
        sources = [
            {"dataset": s.dataset, "source_mode": s.source_mode, "row_count": s.row_count}
            for s in self._gateway.describe_sources()
        ]
        return {
            "workspace_dir": str(self._workspace_dir),
            "duckdb_ready": self.duckdb_path.exists(),
            "gateway_sources": sources,
        }

    def oee_summary(self, workcenter_id: str | None = None) -> list[dict[str, Any]]:
        """Query Gold ISO 22400 shift OEE metrics via DuckDB read_only=True."""
        sql = "SELECT * FROM fct_oee_shift_iso22400"
        params: list[Any] = []
        if workcenter_id is not None:
            sql += " WHERE workcenter_id = ?"
            params.append(workcenter_id)
        sql += " ORDER BY shift_date, shift_id, workcenter_id"
        return self._query_gold(sql, params)

    def downtime_mtbf(self, workcenter_id: str | None = None) -> list[dict[str, Any]]:
        """Query Gold reliability MTBF/MTTR metrics via DuckDB read_only=True."""
        sql = "SELECT * FROM fct_machine_downtime_mtbf"
        params: list[Any] = []
        if workcenter_id is not None:
            sql += " WHERE workcenter_id = ?"
            params.append(workcenter_id)
        sql += " ORDER BY shift_date, workcenter_id"
        return self._query_gold(sql, params)

    def fluvial_risk(self, risk_status: str | None = None) -> list[dict[str, Any]]:
        """Query Gold Amazon fluvial safety stock & line starvation risk."""
        sql = "SELECT * FROM fct_fluvial_safety_stock"
        params: list[Any] = []
        if risk_status is not None:
            normalized = risk_status.strip().upper()
            if normalized not in ALLOWED_FLUVIAL_RISKS:
                raise ValueError(f"Invalid fluvial risk_status: {risk_status!r}")
            sql += " WHERE fluvial_risk_status = ?"
            params.append(normalized)
        sql += " ORDER BY days_of_cover ASC, bom_sku ASC"
        return self._query_gold(sql, params)

    def pin_compliance(self, risk_status: str | None = None) -> list[dict[str, Any]]:
        """Query Gold Suframa 120d PIN & PPB compliance audit."""
        sql = "SELECT * FROM fct_zfm_pin_ppb_compliance"
        params: list[Any] = []
        if risk_status is not None:
            normalized = risk_status.strip().upper()
            if normalized not in ALLOWED_PIN_RISKS:
                raise ValueError(f"Invalid PIN risk_status: {risk_status!r}")
            sql += " WHERE pin_risk_status = ?"
            params.append(normalized)
        sql += " ORDER BY days_remaining_120d ASC, nfe_access_key ASC"
        return self._query_gold(sql, params)

    def sre_alerts(
        self,
        *,
        execute: bool = False,
        confirm: bool = False,
        max_alerts: int = 10,
    ) -> dict[str, Any]:
        """Collect Gold SRE incidents and dispatch idempotently (--dry-run default)."""
        dispatcher = SreAlertDispatcher(
            self._workspace_dir / "sre_dispatch_ledger.sqlite",
            max_alerts_per_run=max_alerts,
        )
        incidents = dispatcher.collect_incidents(
            self.downtime_mtbf(),
            self.fluvial_risk(),
            self.pin_compliance(),
        )
        return dispatcher.dispatch(
            incidents,
            execute=execute,
            confirm=confirm,
            max_alerts=max_alerts,
        )
