"""Phase 01 Zero-Trust tests: Sparkplug B simulator, Edge WAL outbox, FSM, and Bronze."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from zfm_industrial_oee.edge import EdgeOutboxStore, PurdueDmzGuard, SparkplugSessionTracker
from zfm_industrial_oee.exceptions import OutboundOnlyViolationError, PrivacyBoundaryError
from zfm_industrial_oee.ingestion import BronzeParquetIngestor, OdcsSparkplugValidator
from zfm_industrial_oee.simulator import (
    IndustrialTelemetrySimulator,
    MachineState,
    SparkplugEnvelope,
    SparkplugMsgType,
    TelemetryMetrics,
    build_uns_topic,
    compute_payload_sha256,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_simulator_determinism_families_and_seq_wraparound() -> None:
    """Verify bit-for-bit seed=42 determinism, all 4 families, and 255 -> 0 wrap-around."""
    frames_a = IndustrialTelemetrySimulator(seed=42).generate_shift_telemetry(frames_per_device=270)
    frames_b = IndustrialTelemetrySimulator(seed=42).generate_shift_telemetry(frames_per_device=270)
    assert [f.model_dump() for f in frames_a] == [f.model_dump() for f in frames_b]
    assert {f.device_id for f in frames_a} == {"smt_01", "wave_01", "inj_01", "qa_01"}

    wave_seqs = [f.msg_seq for f in frames_a if f.device_id == "wave_01"]
    idx_255 = wave_seqs.index(255)
    assert wave_seqs[idx_255 + 1] == 0


def test_purdue_outbound_only_guard_and_static_check() -> None:
    """Reject NCMD/DCMD at DMZ/ODCS boundaries and verify no inbound PLC socket/commands in src/."""
    for cmd in ("NCMD", "DCMD"):
        with pytest.raises(OutboundOnlyViolationError):
            PurdueDmzGuard.assert_outbound_only(cmd)
        with pytest.raises(OutboundOnlyViolationError):
            PurdueDmzGuard.assert_outbound_only("NDATA", topic=f"spBv1.0/PIM_MANAUS/{cmd}/edge_pim_01/smt_01")

    env, err = OdcsSparkplugValidator().validate({"msg_type": "NCMD", "topic": "spBv1.0/PIM_MANAUS/NCMD/e/d"})
    assert env is None and err is not None and "outbound_only_violation" in err

    for py_file in (REPO_ROOT / "src" / "zfm_industrial_oee").rglob("*.py"):
        if py_file.name == "dmz_guard.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                mod = getattr(node, "module", "") or ""
                assert "socket" not in mod and all(a.name != "socket" for a in node.names)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value not in {"NCMD", "DCMD"}
    assert {m.value for m in SparkplugMsgType}.isdisjoint({"NCMD", "DCMD"})


def test_privacy_boundary_blocks_real_data_inside_repo(tmp_path: Path) -> None:
    """Enforce POP_T_154 / POP_T_009 path shielding via PrivacyBoundaryError."""
    with pytest.raises(PrivacyBoundaryError):
        PurdueDmzGuard.assert_safe_output_path(
            REPO_ROOT / "data" / "bronze" / "real_plant.parquet", repo_root=REPO_ROOT, is_real_client_data=True
        )
    with pytest.raises(PrivacyBoundaryError):
        PurdueDmzGuard.assert_safe_output_path(REPO_ROOT / ".env.local", repo_root=REPO_ROOT)

    ext = PurdueDmzGuard.assert_safe_output_path(tmp_path / "client.parquet", repo_root=REPO_ROOT, is_real_client_data=True)
    assert ext == (tmp_path / "client.parquet").resolve()


def test_edge_outbox_wal_and_bronze_quarantine_idempotency(tmp_path: Path) -> None:
    """Verify SQLite WAL deduplication, Bronze ZSTD writes, and quarantine isolation."""
    frames = IndustrialTelemetrySimulator(seed=42).generate_shift_telemetry(frames_per_device=40)
    outbox = EdgeOutboxStore(tmp_path / "edge_outbox.sqlite")
    assert outbox.get_journal_mode() == "wal"

    res1 = outbox.enqueue_batch(frames, batch_id="batch_01")
    res2 = outbox.enqueue_batch(frames, batch_id="batch_01_replay")
    assert res1.inserted_count == len(frames) and res2.inserted_count == 0
    assert res2.duplicate_count == len(frames) and res1.batch_sha256 == res2.batch_sha256
    assert outbox.count_rows() == len(frames)

    malformed = [
        {"edge_node_id": "e1", "device_id": "d1", "msg_type": "NCMD", "bd_seq": 99, "msg_seq": 1, "event_ts_utc": "2026-12-01T10:00:00+00:00", "payload_sha256": "a" * 64},
        {"edge_node_id": "e1", "device_id": "d1", "msg_type": "DDATA", "bd_seq": 99, "msg_seq": 999, "event_ts_utc": "2026-12-01T10:01:00+00:00", "opcua_node_id": "BAD", "payload_sha256": "b" * 64},
    ]
    outbox.enqueue_batch(malformed, batch_id="batch_02_bad")

    ingestor = BronzeParquetIngestor(outbox, tmp_path / "bronze", tmp_path / "quarantine")
    summary = ingestor.flush_pending(batch_label="run1")
    assert summary.valid_written == len(frames) and summary.quarantined == 2
    assert summary.quarantine_file and len(Path(summary.quarantine_file).read_text("utf-8").splitlines()) == 2
    assert pq.read_metadata(Path(summary.parquet_files[0])).row_group(0).column(0).compression == "ZSTD"

    replay = ingestor.flush_pending(batch_label="run2_empty")
    assert replay.records_read == 0 and replay.valid_written == 0


def _make_env(msg_type: SparkplugMsgType, bd_seq: int, msg_seq: int, ts_utc: datetime, state: MachineState) -> SparkplugEnvelope:
    metrics = TelemetryMetrics(
        machine_state=state, good_count_delta=10 if state == MachineState.RUNNING else 0,
        scrap_count_delta=0, rework_count_delta=0, ideal_cycle_time_sec=4.5, temp_c=42.0,
        vib_rms_mm_s=1.3, kwh_total=105.0, downtime_reason_code=None, work_order_id="WO_TEST", ppb_stage="SMT_MOUNTED",
    )
    opcua = "ns=2;s=PIM_MANAUS.L01.SMT_01.TelemetryFrame"
    sha = compute_payload_sha256(
        edge_node_id="edge_pim_01", device_id="smt_01", msg_type=msg_type.value,
        bd_seq=bd_seq, msg_seq=msg_seq, event_ts_utc=ts_utc, opcua_node_id=opcua,
        metrics_dict=metrics.model_dump(mode="json"),
    )
    return SparkplugEnvelope(
        topic=build_uns_topic(msg_type, "edge_pim_01", "smt_01"), edge_node_id="edge_pim_01",
        device_id="smt_01", msg_type=msg_type, bd_seq=bd_seq, msg_seq=msg_seq,
        event_ts_utc=ts_utc, opcua_node_id=opcua, metrics=metrics, payload_sha256=sha,
    )


def test_state_machine_ndeath_comm_loss_and_orphan_discard() -> None:
    """Verify NDEATH/TTL transitions to COMM_LOSS_UNACCOUNTED and discards orphan NDEATH."""
    tracker = SparkplugSessionTracker(ttl_seconds=180)
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

    tracker.apply(_make_env(SparkplugMsgType.NBIRTH, 2, 0, t0, MachineState.IDLE))
    tracker.apply(_make_env(SparkplugMsgType.DDATA, 2, 1, t0 + timedelta(seconds=60), MachineState.RUNNING))

    orphan = tracker.apply(_make_env(SparkplugMsgType.NDEATH, 1, 2, t0 + timedelta(seconds=90), MachineState.COMM_LOSS_UNACCOUNTED))
    assert orphan.ignored_orphan is True and orphan.current_state == MachineState.RUNNING
    assert tracker.get_orphan_ndeath_count("edge_pim_01", "smt_01") == 1

    death = tracker.apply(_make_env(SparkplugMsgType.NDEATH, 2, 3, t0 + timedelta(seconds=120), MachineState.COMM_LOSS_UNACCOUNTED))
    assert death.ignored_orphan is False and death.current_state == MachineState.COMM_LOSS_UNACCOUNTED

    tracker.apply(_make_env(SparkplugMsgType.NBIRTH, 3, 0, t0 + timedelta(seconds=240), MachineState.IDLE))
    tracker.apply(_make_env(SparkplugMsgType.DDATA, 3, 1, t0 + timedelta(seconds=300), MachineState.RUNNING))
    gap = tracker.apply(_make_env(SparkplugMsgType.DDATA, 3, 2, t0 + timedelta(seconds=600), MachineState.RUNNING))

    assert any(iv.state == MachineState.COMM_LOSS_UNACCOUNTED and iv.duration_sec == 300 for iv in gap.emitted_intervals)
    intervals = tracker.get_intervals("edge_pim_01", "smt_01")
    assert sum(iv.duration_sec for iv in intervals if iv.state == MachineState.RUNNING) == 60
    assert sum(iv.duration_sec for iv in intervals if iv.state == MachineState.COMM_LOSS_UNACCOUNTED) == 420
