"""Deterministic industrial Sparkplug B v3.0 & OPC-UA telemetry generator."""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from zfm_industrial_oee.simulator.models import (
    MachineState,
    SparkplugEnvelope,
    SparkplugMsgType,
    TelemetryMetrics,
    build_uns_topic,
    compute_payload_sha256,
)

MANAUS_TZ = timezone(timedelta(hours=-4), name="America/Manaus")
DEFAULT_REFERENCE_DIR = Path(__file__).resolve().parents[3] / "data" / "reference"
LINE_BY_FAMILY = {
    "SMT_PICK_PLACE": "L01",
    "WAVE_SOLDERING": "L01",
    "INJECTION_MOLDING": "L02",
    "QA_TEST_BENCH": "L01",
}


@dataclass(frozen=True)
class WorkcenterSpec:
    """Catalog configuration loaded from bom_ppb_catalog.csv."""

    bom_sku: str
    workcenter_family: str
    workcenter_id: str
    edge_node_id: str
    device_id: str
    ideal_cycle_time_sec: float
    required_ppb_stage: str
    max_scrap_tolerance_ratio: float


class IndustrialTelemetrySimulator:
    """Deterministic simulator (seed=42) emitting Sparkplug B v3.0 envelopes."""

    def __init__(self, seed: int = 42, reference_dir: Path | None = None) -> None:
        self._seed = seed
        self._rng = random.Random(seed)
        self._reference_dir = reference_dir or DEFAULT_REFERENCE_DIR
        self._workcenters = self._load_workcenters()

    def _load_workcenters(self) -> list[WorkcenterSpec]:
        catalog_path = self._reference_dir / "bom_ppb_catalog.csv"
        with catalog_path.open("r", encoding="utf-8", newline="") as handle:
            return [
                WorkcenterSpec(
                    bom_sku=r["bom_sku"],
                    workcenter_family=r["workcenter_family"],
                    workcenter_id=r["workcenter_id"],
                    edge_node_id=r["edge_node_id"],
                    device_id=r["device_id"],
                    ideal_cycle_time_sec=float(r["ideal_cycle_time_sec"]),
                    required_ppb_stage=r["required_ppb_stage"],
                    max_scrap_tolerance_ratio=float(r["max_scrap_tolerance_ratio"]),
                )
                for r in csv.DictReader(handle)
            ]

    @staticmethod
    def _build_envelope(
        spec: WorkcenterSpec,
        msg_type: SparkplugMsgType,
        bd_seq: int,
        msg_seq: int,
        event_ts_utc: datetime,
        metrics: TelemetryMetrics,
    ) -> SparkplugEnvelope:
        line = LINE_BY_FAMILY[spec.workcenter_family]
        opcua_node_id = f"ns=2;s=PIM_MANAUS.{line}.{spec.workcenter_id}.TelemetryFrame"
        sha = compute_payload_sha256(
            edge_node_id=spec.edge_node_id,
            device_id=spec.device_id,
            msg_type=msg_type.value,
            bd_seq=bd_seq,
            msg_seq=msg_seq,
            event_ts_utc=event_ts_utc,
            opcua_node_id=opcua_node_id,
            metrics_dict=metrics.model_dump(mode="json"),
        )
        return SparkplugEnvelope(
            topic=build_uns_topic(msg_type, spec.edge_node_id, spec.device_id),
            edge_node_id=spec.edge_node_id,
            device_id=spec.device_id,
            msg_type=msg_type,
            bd_seq=bd_seq,
            msg_seq=msg_seq,
            event_ts_utc=event_ts_utc,
            opcua_node_id=opcua_node_id,
            metrics=metrics,
            payload_sha256=sha,
        )

    def _simulate_device_shift(
        self,
        spec: WorkcenterSpec,
        shift_start_utc: datetime,
        frames_per_device: int,
        inject_comm_loss: bool,
        inject_orphan_ndeath: bool,
    ) -> list[SparkplugEnvelope]:
        envelopes: list[SparkplugEnvelope] = []
        bd_seq, seq, kwh_total = 1, 0, 100.0
        wo_id = f"WO_20261202_{spec.workcenter_id}"

        def emit(
            msg_type: SparkplugMsgType,
            step_idx: int,
            state: MachineState,
            good: int = 0,
            scrap: int = 0,
            rework: int = 0,
            reason: str | None = None,
            temp_bias: float = 0.0,
            vib_bias: float = 0.0,
            override_bd_seq: int | None = None,
        ) -> None:
            nonlocal seq, kwh_total
            ts_utc = shift_start_utc + timedelta(seconds=step_idx * 60)
            if state == MachineState.RUNNING:
                kwh_total = round(kwh_total + 0.65 + self._rng.uniform(0.0, 0.15), 4)
            metrics = TelemetryMetrics(
                machine_state=state,
                good_count_delta=good,
                scrap_count_delta=scrap,
                rework_count_delta=rework,
                ideal_cycle_time_sec=spec.ideal_cycle_time_sec,
                temp_c=round(42.0 + temp_bias + self._rng.uniform(-0.5, 0.8), 2),
                vib_rms_mm_s=round(1.2 + vib_bias + self._rng.uniform(0.0, 0.25), 3),
                kwh_total=kwh_total,
                downtime_reason_code=reason,
                work_order_id=wo_id,
                ppb_stage=spec.required_ppb_stage,
            )
            used_bd = override_bd_seq if override_bd_seq is not None else bd_seq
            envelopes.append(self._build_envelope(spec, msg_type, used_bd, seq, ts_utc, metrics))
            seq = (seq + 1) % 256

        emit(SparkplugMsgType.NBIRTH, 0, MachineState.IDLE, reason="SESSION_START")
        emit(SparkplugMsgType.DBIRTH, 0, MachineState.IDLE, reason="DEVICE_BIND")

        for step in range(1, frames_per_device):
            if step <= 5:
                emit(SparkplugMsgType.DDATA, step, MachineState.PLANNED_DOWN, reason="SHIFT_SETUP")
                continue
            if inject_comm_loss and spec.workcenter_id == "SMT_01":
                if step == 120:
                    emit(SparkplugMsgType.NDEATH, step, MachineState.COMM_LOSS_UNACCOUNTED, reason="LINK_DROP")
                    continue
                if 121 <= step <= 123:
                    continue
                if step == 124:
                    bd_seq, seq = bd_seq + 1, 0
                    emit(SparkplugMsgType.NBIRTH, step, MachineState.IDLE, reason="RECONNECT")
                    emit(SparkplugMsgType.DBIRTH, step, MachineState.IDLE, reason="REBIND")
                    if inject_orphan_ndeath:
                        emit(
                            SparkplugMsgType.NDEATH, step, MachineState.COMM_LOSS_UNACCOUNTED,
                            reason="STALE_SESSION_LWT", override_bd_seq=bd_seq - 1,
                        )
                    continue
            if 60 <= step <= 64:
                reason = "MICRO_STOP_FEEDER" if step < 62 else "CORRECTIVE_JAM"
                emit(SparkplugMsgType.DDATA, step, MachineState.UNPLANNED_DOWN, reason=reason, temp_bias=6.5, vib_bias=1.8)
                continue

            pre_fault = 56 <= step <= 59
            nominal = max(1, int(60.0 / spec.ideal_cycle_time_sec))
            scrap = int(self._rng.random() < spec.max_scrap_tolerance_ratio)
            rework = int(self._rng.random() < 0.01)
            good = max(0, nominal - scrap - rework)
            emit(
                SparkplugMsgType.DDATA, step, MachineState.RUNNING,
                good=good, scrap=scrap, rework=rework,
                temp_bias=4.5 if pre_fault else 0.0, vib_bias=1.4 if pre_fault else 0.0,
            )
        return envelopes

    def generate_shift_telemetry(
        self,
        *,
        frames_per_device: int = 270,
        inject_comm_loss: bool = True,
        inject_orphan_ndeath: bool = True,
        inject_out_of_order: bool = True,
    ) -> list[SparkplugEnvelope]:
        """Generate deterministic multi-workcenter Sparkplug B telemetry for Shift T1."""
        self._rng = random.Random(self._seed)
        shift_start_utc = datetime(2026, 12, 1, 6, 0, 0, tzinfo=MANAUS_TZ).astimezone(UTC)
        frames: list[SparkplugEnvelope] = []
        for spec in self._workcenters:
            frames.extend(
                self._simulate_device_shift(
                    spec, shift_start_utc, frames_per_device, inject_comm_loss, inject_orphan_ndeath
                )
            )
        if inject_out_of_order and len(frames) >= 20:
            frames.insert(15, frames.pop(10))
        return frames
