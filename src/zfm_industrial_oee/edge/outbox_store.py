"""SQLite WAL Store-and-Forward edge outbox with SHA-256 manifests and idempotent deduplication."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BatchIngestResult:
    """Summary returned after persisting a batch into the SQLite WAL edge outbox."""

    batch_id: str
    batch_sha256: str
    row_count: int
    inserted_count: int
    duplicate_count: int


@dataclass(frozen=True)
class OutboxRecord:
    """Row fetched from edge_outbox ordered by monotonic outbox_seq."""

    outbox_seq: int
    batch_id: str
    edge_node_id: str
    device_id: str
    msg_type: str
    bd_seq: int
    msg_seq: int
    event_ts_utc: str
    payload_sha256: str
    raw_json: str


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS edge_outbox (
    outbox_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL, edge_node_id TEXT NOT NULL, device_id TEXT NOT NULL,
    msg_type TEXT NOT NULL, bd_seq INTEGER NOT NULL, msg_seq INTEGER NOT NULL,
    event_ts_utc TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
    raw_json TEXT NOT NULL, ingested_at_utc TEXT NOT NULL,
    UNIQUE (edge_node_id, device_id, bd_seq, msg_seq, event_ts_utc, payload_sha256)
);
CREATE TABLE IF NOT EXISTS outbox_manifests (
    batch_id TEXT PRIMARY KEY, batch_sha256 TEXT NOT NULL, row_count INTEGER NOT NULL,
    inserted_count INTEGER NOT NULL, duplicate_count INTEGER NOT NULL, created_at_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS flush_watermarks (
    consumer_id TEXT PRIMARY KEY, last_flushed_seq INTEGER NOT NULL, updated_at_utc TEXT NOT NULL
);
"""


class EdgeOutboxStore:
    """Durable SQLite WAL buffer protecting edge telemetry against link blackouts."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._session() as conn:
            conn.executescript(_SCHEMA_SQL)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def get_journal_mode(self) -> str:
        """Return active SQLite journal mode (expected: wal)."""
        with self._session() as conn:
            row = conn.execute("PRAGMA journal_mode;").fetchone()
        return str(row[0]).lower() if row else ""

    @staticmethod
    def _serialize_frame(frame: Mapping[str, Any] | Any) -> tuple[dict[str, Any], str]:
        if hasattr(frame, "model_dump"):
            payload = frame.model_dump(mode="json")
        elif isinstance(frame, Mapping):
            payload = dict(frame)
        else:
            raise TypeError(f"Unsupported frame type for outbox: {type(frame)!r}")
        return payload, json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def enqueue_batch(self, raw_frames: Iterable[Mapping[str, Any] | Any], *, batch_id: str) -> BatchIngestResult:
        """Persist raw frames idempotently and seal the batch with a SHA-256 manifest."""
        serialized = [self._serialize_frame(f) for f in raw_frames]
        now_utc = datetime.now(UTC).isoformat()
        batch_hasher = hashlib.sha256()
        inserted = 0

        with self._session() as conn:
            for payload, raw_json in serialized:
                batch_hasher.update(raw_json.encode("utf-8"))
                cur = conn.execute(
                    "INSERT OR IGNORE INTO edge_outbox (batch_id, edge_node_id, device_id, msg_type, "
                    "bd_seq, msg_seq, event_ts_utc, payload_sha256, raw_json, ingested_at_utc) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        batch_id, str(payload.get("edge_node_id", "UNKNOWN")),
                        str(payload.get("device_id", "UNKNOWN")), str(payload.get("msg_type", "UNKNOWN")),
                        int(payload.get("bd_seq", -1)), int(payload.get("msg_seq", -1)),
                        str(payload.get("event_ts_utc", "")), str(payload.get("payload_sha256", "")),
                        raw_json, now_utc,
                    ),
                )
                inserted += int(cur.rowcount > 0)
            batch_sha256 = batch_hasher.hexdigest()
            dups = len(serialized) - inserted
            conn.execute(
                "INSERT OR REPLACE INTO outbox_manifests VALUES (?, ?, ?, ?, ?, ?)",
                (batch_id, batch_sha256, len(serialized), inserted, dups, now_utc),
            )
        return BatchIngestResult(batch_id, batch_sha256, len(serialized), inserted, dups)

    def read_unflushed(self, consumer_id: str, limit: int = 10000) -> list[OutboxRecord]:
        """Return buffered rows strictly above the consumer's last committed watermark."""
        with self._session() as conn:
            wm = conn.execute("SELECT last_flushed_seq FROM flush_watermarks WHERE consumer_id = ?", (consumer_id,)).fetchone()
            last_seq = int(wm["last_flushed_seq"]) if wm else 0
            rows = conn.execute(
                "SELECT outbox_seq, batch_id, edge_node_id, device_id, msg_type, bd_seq, msg_seq, "
                "event_ts_utc, payload_sha256, raw_json FROM edge_outbox "
                "WHERE outbox_seq > ? ORDER BY outbox_seq ASC LIMIT ?",
                (last_seq, limit),
            ).fetchall()
        return [OutboxRecord(**dict(r)) for r in rows]

    def commit_watermark(self, consumer_id: str, last_seq: int) -> None:
        """Advance consumer flush watermark monotonically."""
        now_utc = datetime.now(UTC).isoformat()
        with self._session() as conn:
            conn.execute(
                "INSERT INTO flush_watermarks (consumer_id, last_flushed_seq, updated_at_utc) VALUES (?, ?, ?) "
                "ON CONFLICT(consumer_id) DO UPDATE SET "
                "last_flushed_seq = MAX(flush_watermarks.last_flushed_seq, excluded.last_flushed_seq), "
                "updated_at_utc = excluded.updated_at_utc",
                (consumer_id, last_seq, now_utc),
            )

    def count_rows(self) -> int:
        """Return total deduplicated frames currently stored in edge_outbox."""
        with self._session() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM edge_outbox;").fetchone()
        return int(row["cnt"]) if row else 0
