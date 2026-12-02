"""Idempotent SRE alert dispatcher with SQLite WAL ledger and mandatory --dry-run guard."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from zfm_industrial_oee.exceptions import HumanConfirmationError

_LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS sre_dispatch_ledger (
    incident_key TEXT PRIMARY KEY,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    dispatched_at_utc TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class SreIncident:
    """SRE incident payload aligned with ops-sla-telemetry-lakehouse (POP_T_182)."""

    incident_key: str
    severity: str
    category: str
    source_repo: str
    target_inbox: str
    priority: int
    summary: str
    details: dict[str, Any]


class DispatchLedger:
    """SQLite WAL deduplication ledger preventing duplicate alerts during replay storms."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_LEDGER_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def record_if_new(self, incident: SreIncident) -> bool:
        """Insert incident_key if unseen; return True when newly recorded."""
        now_utc = datetime.now(UTC).isoformat()
        payload = json.dumps(asdict(incident), sort_keys=True, separators=(",", ":"))
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO sre_dispatch_ledger "
                "(incident_key, severity, category, payload_json, dispatched_at_utc) "
                "VALUES (?, ?, ?, ?, ?)",
                (incident.incident_key, incident.severity, incident.category, payload, now_utc),
            )
            return cur.rowcount > 0

    def count_dispatched(self) -> int:
        """Return count of unique incidents recorded in the dispatch ledger."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM sre_dispatch_ledger;").fetchone()
        return int(row["cnt"]) if row else 0


class SreAlertDispatcher:
    """Collects Gold OEE/Fluvial/PIN incidents and dispatches safely with --dry-run default."""

    def __init__(self, ledger_path: Path, max_alerts_per_run: int = 10) -> None:
        self._ledger = DispatchLedger(ledger_path)
        self._max_alerts_per_run = max_alerts_per_run

    @staticmethod
    def collect_incidents(
        downtime_rows: list[dict[str, Any]],
        fluvial_rows: list[dict[str, Any]],
        pin_rows: list[dict[str, Any]],
    ) -> list[SreIncident]:
        """Derive deterministic SEV-1..SEV-2 SRE incidents from Gold marts."""
        incidents: list[SreIncident] = []
        for row in downtime_rows:
            if int(row.get("total_repair_sec") or 0) > 180:
                wc = str(row["workcenter_id"])
                dt = str(row["shift_date"])
                incidents.append(
                    SreIncident(
                        incident_key=f"STOP_GT_3M:{dt}:{wc}",
                        severity="SEV-2",
                        category="CRITICAL_STOP_GT_3M",
                        source_repo="zfm-industrial-oee-iot-lakehouse",
                        target_inbox="00_INBOX_AGENTES",
                        priority=5,
                        summary=f"Critical downtime > 3m on {wc} ({row['total_repair_sec']}s)",
                        details={"shift_date": dt, "workcenter_id": wc, "total_repair_sec": row["total_repair_sec"]},
                    )
                )

        for row in fluvial_rows:
            status = str(row.get("fluvial_risk_status", ""))
            if status in {"CRITICAL_STARVATION_RISK", "LINE_STARVATION_RISK"}:
                sku = str(row["bom_sku"])
                sev = "SEV-1" if status == "CRITICAL_STARVATION_RISK" else "SEV-2"
                incidents.append(
                    SreIncident(
                        incident_key=f"FLUVIAL:{status}:{sku}",
                        severity=sev,
                        category="LINE_STARVATION_RISK",
                        source_repo="zfm-industrial-oee-iot-lakehouse",
                        target_inbox="00_INBOX_AGENTES",
                        priority=5,
                        summary=f"{status} for {sku} (cover={row['days_of_cover']}d, LT={row['drought_adjusted_lead_time_days']}d)",
                        details={"bom_sku": sku, "days_of_cover": row["days_of_cover"], "risk_status": status},
                    )
                )

        for row in pin_rows:
            key = str(row["nfe_access_key"])
            pin_status = str(row.get("pin_risk_status", ""))
            if pin_status == "EXPIRED_GLOSA_RISK":
                incidents.append(
                    SreIncident(
                        incident_key=f"PIN_EXPIRED:{key}",
                        severity="SEV-1",
                        category="PIN_EXPIRED_GLOSA",
                        source_repo="zfm-industrial-oee-iot-lakehouse",
                        target_inbox="00_INBOX_AGENTES",
                        priority=5,
                        summary=f"Suframa PIN expired (>120d) for NF-e {key[-8:]} (BRL {row['tax_clawback_exposure_brl']})",
                        details={"nfe_access_key": key, "exposure_brl": row["tax_clawback_exposure_brl"]},
                    )
                )
            elif pin_status == "CRITICAL_LT_15D":
                incidents.append(
                    SreIncident(
                        incident_key=f"PIN_CRIT_15D:{key}",
                        severity="SEV-2",
                        category="PIN_CRITICAL_LT_15D",
                        source_repo="zfm-industrial-oee-iot-lakehouse",
                        target_inbox="00_INBOX_AGENTES",
                        priority=5,
                        summary=f"Suframa PIN < 15d remaining for NF-e {key[-8:]} ({row['days_remaining_120d']}d)",
                        details={"nfe_access_key": key, "days_remaining_120d": row["days_remaining_120d"]},
                    )
                )
            if row.get("ppb_stage_verified") is False:
                incidents.append(
                    SreIncident(
                        incident_key=f"PPB_MISSING:{key}",
                        severity="SEV-2",
                        category="PPB_STAGE_VIOLATION",
                        source_repo="zfm-industrial-oee-iot-lakehouse",
                        target_inbox="00_INBOX_AGENTES",
                        priority=5,
                        summary=f"PPB stage not verified in OT telemetry for {row['bom_sku']} (NF-e {key[-8:]})",
                        details={"nfe_access_key": key, "bom_sku": row["bom_sku"]},
                    )
                )

        return sorted(incidents, key=lambda inc: (inc.severity, inc.incident_key))

    def dispatch(
        self,
        incidents: list[SreIncident],
        *,
        execute: bool = False,
        confirm: bool = False,
        max_alerts: int | None = None,
    ) -> dict[str, Any]:
        """Plan or execute idempotent SRE dispatch (always dry-run by default)."""
        if execute and not confirm:
            raise HumanConfirmationError(
                "External SRE alert dispatch requires both --execute and --confirm (POP_T_182)."
            )
        limit = self._max_alerts_per_run if max_alerts is None else max_alerts
        if limit <= 0:
            raise ValueError("max_alerts must be positive.")

        capped = incidents[:limit]
        serialized = [asdict(inc) for inc in capped]
        if not execute:
            return {
                "mode": "dry_run",
                "external_dispatched": 0,
                "skipped_duplicates": 0,
                "planned_count": len(capped),
                "total_detected": len(incidents),
                "incidents": serialized,
            }

        dispatched = 0
        skipped = 0
        for inc in capped:
            if self._ledger.record_if_new(inc):
                dispatched += 1
            else:
                skipped += 1

        return {
            "mode": "execute",
            "external_dispatched": dispatched,
            "skipped_duplicates": skipped,
            "planned_count": len(capped),
            "total_detected": len(incidents),
            "incidents": serialized,
        }
