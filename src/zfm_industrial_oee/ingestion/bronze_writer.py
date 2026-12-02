"""Bronze Parquet ZSTD writer consuming EdgeOutboxStore with ODCS v3.1 quarantine."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from zfm_industrial_oee.edge.dmz_guard import PurdueDmzGuard
from zfm_industrial_oee.edge.outbox_store import EdgeOutboxStore, OutboxRecord
from zfm_industrial_oee.ingestion.odcs_validator import OdcsSparkplugValidator

MANAUS_TZ = timezone(timedelta(hours=-4), name="America/Manaus")
REPO_ROOT = Path(__file__).resolve().parents[3]
CONSUMER_ID = "bronze_parquet"

BRONZE_ARROW_SCHEMA = pa.schema([
    ("outbox_seq", pa.int64()), ("batch_id", pa.string()), ("topic", pa.string()),
    ("edge_node_id", pa.string()), ("device_id", pa.string()), ("msg_type", pa.string()),
    ("bd_seq", pa.int64()), ("msg_seq", pa.int32()),
    ("event_ts_utc", pa.timestamp("us", tz="UTC")), ("event_date_manaus", pa.string()),
    ("opcua_node_id", pa.string()), ("machine_state", pa.string()),
    ("good_count_delta", pa.int64()), ("scrap_count_delta", pa.int64()),
    ("rework_count_delta", pa.int64()), ("ideal_cycle_time_sec", pa.float64()),
    ("temp_c", pa.float64()), ("vib_rms_mm_s", pa.float64()), ("kwh_total", pa.float64()),
    ("downtime_reason_code", pa.string()), ("work_order_id", pa.string()),
    ("ppb_stage", pa.string()), ("metrics_json", pa.string()), ("payload_sha256", pa.string()),
])


@dataclass(frozen=True)
class BronzeFlushSummary:
    """Result returned by one incremental flush from edge outbox to Bronze Parquet."""

    records_read: int
    valid_written: int
    quarantined: int
    last_committed_seq: int
    parquet_files: tuple[str, ...]
    quarantine_file: str | None


class BronzeParquetIngestor:
    """Consumes EdgeOutboxStore via watermark, writing Parquet ZSTD and isolating bad frames."""

    def __init__(
        self,
        outbox: EdgeOutboxStore,
        bronze_dir: Path,
        quarantine_dir: Path,
        *,
        validator: OdcsSparkplugValidator | None = None,
        is_real_client_data: bool = False,
    ) -> None:
        self._outbox = outbox
        self._bronze_dir = PurdueDmzGuard.assert_safe_output_path(
            bronze_dir, repo_root=REPO_ROOT, is_real_client_data=is_real_client_data
        )
        self._quarantine_dir = PurdueDmzGuard.assert_safe_output_path(
            quarantine_dir, repo_root=REPO_ROOT, is_real_client_data=is_real_client_data
        )
        self._validator = validator or OdcsSparkplugValidator()

    def flush_pending(self, *, batch_label: str = "flush", limit: int = 10000) -> BronzeFlushSummary:
        """Read unflushed outbox frames, write Parquet ZSTD partitions, and quarantine errors."""
        records = self._outbox.read_unflushed(CONSUMER_ID, limit=limit)
        if not records:
            return BronzeFlushSummary(0, 0, 0, 0, (), None)

        by_date: dict[str, list[dict[str, object]]] = {}
        quarantine_rows: list[dict[str, object]] = []
        for rec in records:
            self._classify_record(rec, by_date, quarantine_rows)

        last_seq = records[-1].outbox_seq
        parquet_files: list[str] = []
        for event_date, rows in sorted(by_date.items()):
            part_dir = self._bronze_dir / f"event_date_manaus={event_date}"
            part_dir.mkdir(parents=True, exist_ok=True)
            out_file = part_dir / f"part-{batch_label}-{last_seq}.parquet"
            pq.write_table(pa.Table.from_pylist(rows, schema=BRONZE_ARROW_SCHEMA), out_file, compression="zstd")
            parquet_files.append(str(out_file))

        quarantine_file: str | None = None
        if quarantine_rows:
            self._quarantine_dir.mkdir(parents=True, exist_ok=True)
            q_path = self._quarantine_dir / f"quarantine-{batch_label}-{last_seq}.jsonl"
            q_path.write_text("\n".join(json.dumps(i, sort_keys=True) for i in quarantine_rows) + "\n", encoding="utf-8")
            quarantine_file = str(q_path)

        self._outbox.commit_watermark(CONSUMER_ID, last_seq)
        return BronzeFlushSummary(
            len(records), sum(len(r) for r in by_date.values()), len(quarantine_rows),
            last_seq, tuple(parquet_files), quarantine_file,
        )

    def _classify_record(
        self,
        rec: OutboxRecord,
        by_date: dict[str, list[dict[str, object]]],
        quarantine_rows: list[dict[str, object]],
    ) -> None:
        try:
            payload = json.loads(rec.raw_json)
        except json.JSONDecodeError as exc:
            quarantine_rows.append({"outbox_seq": rec.outbox_seq, "batch_id": rec.batch_id, "error_reason": f"invalid_json: {exc}"})
            return

        env, error = self._validator.validate(payload)
        if error is not None or env is None:
            quarantine_rows.append({"outbox_seq": rec.outbox_seq, "batch_id": rec.batch_id, "error_reason": error or "invalid"})
            return

        dt_manaus = env.event_ts_utc.astimezone(MANAUS_TZ).date().isoformat()
        m = env.metrics
        by_date.setdefault(dt_manaus, []).append({
            "outbox_seq": rec.outbox_seq, "batch_id": rec.batch_id, "topic": env.topic,
            "edge_node_id": env.edge_node_id, "device_id": env.device_id, "msg_type": env.msg_type.value,
            "bd_seq": env.bd_seq, "msg_seq": env.msg_seq, "event_ts_utc": env.event_ts_utc,
            "event_date_manaus": dt_manaus, "opcua_node_id": env.opcua_node_id,
            "machine_state": m.machine_state.value, "good_count_delta": m.good_count_delta,
            "scrap_count_delta": m.scrap_count_delta, "rework_count_delta": m.rework_count_delta,
            "ideal_cycle_time_sec": m.ideal_cycle_time_sec, "temp_c": m.temp_c,
            "vib_rms_mm_s": m.vib_rms_mm_s, "kwh_total": m.kwh_total,
            "downtime_reason_code": m.downtime_reason_code, "work_order_id": m.work_order_id,
            "ppb_stage": m.ppb_stage,
            "metrics_json": json.dumps(m.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
            "payload_sha256": env.payload_sha256,
        })
