"""Strict Pydantic models for Eclipse Sparkplug B v3.0 and OPC-UA envelopes."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

OPCUA_NODE_PATTERN = re.compile(
    r"^ns=2;s=PIM_MANAUS\.[A-Z0-9_]+\.[A-Z0-9_]+\.[A-Za-z0-9_]+$"
)
SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


class SparkplugMsgType(StrEnum):
    """Allowed outbound-only Sparkplug B v3.0 message types."""

    NBIRTH = "NBIRTH"
    DBIRTH = "DBIRTH"
    NDATA = "NDATA"
    DDATA = "DDATA"
    NDEATH = "NDEATH"
    DDEATH = "DDEATH"


class MachineState(StrEnum):
    """Operational equipment states aligned with ISO 22400 and NDEATH anti-inflation."""

    RUNNING = "RUNNING"
    IDLE = "IDLE"
    PLANNED_DOWN = "PLANNED_DOWN"
    UNPLANNED_DOWN = "UNPLANNED_DOWN"
    COMM_LOSS_UNACCOUNTED = "COMM_LOSS_UNACCOUNTED"


class WorkcenterFamily(StrEnum):
    """Supported ZFM manufacturing workcenter families."""

    SMT_PICK_PLACE = "SMT_PICK_PLACE"
    WAVE_SOLDERING = "WAVE_SOLDERING"
    INJECTION_MOLDING = "INJECTION_MOLDING"
    QA_TEST_BENCH = "QA_TEST_BENCH"


def build_uns_topic(
    msg_type: SparkplugMsgType | str,
    edge_node_id: str,
    device_id: str,
) -> str:
    """Build canonical Unified Namespace MQTT topic for PIM Manaus."""
    mt = msg_type.value if isinstance(msg_type, SparkplugMsgType) else msg_type
    return f"spBv1.0/PIM_MANAUS/{mt}/{edge_node_id}/{device_id}"


def compute_payload_sha256(
    *,
    edge_node_id: str,
    device_id: str,
    msg_type: str,
    bd_seq: int,
    msg_seq: int,
    event_ts_utc: datetime,
    opcua_node_id: str,
    metrics_dict: dict[str, object],
) -> str:
    """Compute deterministic SHA-256 hex digest for an envelope payload."""
    canonical = {
        "edge_node_id": edge_node_id,
        "device_id": device_id,
        "msg_type": msg_type,
        "bd_seq": bd_seq,
        "msg_seq": msg_seq,
        "event_ts_utc": event_ts_utc.astimezone(UTC).isoformat(),
        "opcua_node_id": opcua_node_id,
        "metrics": metrics_dict,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class TelemetryMetrics(BaseModel):
    """Industrial sensor, counter, and PPB metrics inside a Sparkplug B envelope."""

    model_config = ConfigDict(extra="forbid")

    machine_state: MachineState
    good_count_delta: int = Field(ge=0)
    scrap_count_delta: int = Field(ge=0)
    rework_count_delta: int = Field(ge=0)
    ideal_cycle_time_sec: float = Field(gt=0.0)
    temp_c: float
    vib_rms_mm_s: float = Field(ge=0.0)
    kwh_total: float = Field(ge=0.0)
    downtime_reason_code: str | None = None
    work_order_id: str = Field(min_length=1)
    ppb_stage: str = Field(min_length=1)


class SparkplugEnvelope(BaseModel):
    """Canonical Sparkplug B v3.0 envelope emitted across the Purdue L3.5 DMZ."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    edge_node_id: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    msg_type: SparkplugMsgType
    bd_seq: int = Field(ge=0)
    msg_seq: int = Field(ge=0, le=255)
    event_ts_utc: datetime
    opcua_node_id: str
    metrics: TelemetryMetrics
    payload_sha256: str

    @field_validator("event_ts_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("event_ts_utc must be timezone-aware UTC.")
        return value.astimezone(UTC)

    @field_validator("opcua_node_id")
    @classmethod
    def _validate_opcua(cls, value: str) -> str:
        if not OPCUA_NODE_PATTERN.match(value):
            raise ValueError(f"Invalid OPC-UA node id format: {value}")
        return value

    @field_validator("payload_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        if not SHA256_PATTERN.match(value):
            raise ValueError("payload_sha256 must be a 64-char lowercase hex string.")
        return value
