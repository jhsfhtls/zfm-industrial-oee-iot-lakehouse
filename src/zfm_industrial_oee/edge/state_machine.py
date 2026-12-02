"""Sparkplug B session state machine preventing OEE inflation across NDEATH blackouts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from zfm_industrial_oee.simulator.models import (
    MachineState,
    SparkplugEnvelope,
    SparkplugMsgType,
)


@dataclass(frozen=True)
class IntervalRecord:
    """Closed operational interval for a single device session."""

    edge_node_id: str
    device_id: str
    bd_seq: int
    state: MachineState
    start_ts_utc: datetime
    end_ts_utc: datetime
    duration_sec: int


@dataclass(frozen=True)
class TransitionResult:
    """Outcome of applying a single Sparkplug envelope to the tracker."""

    current_state: MachineState
    active_bd_seq: int
    ignored_orphan: bool = False
    emitted_intervals: tuple[IntervalRecord, ...] = ()


@dataclass
class _DeviceSession:
    active_bd_seq: int = -1
    current_state: MachineState = MachineState.COMM_LOSS_UNACCOUNTED
    state_start_ts_utc: datetime | None = None
    last_trusted_ts_utc: datetime | None = None
    orphan_ndeath_count: int = 0
    intervals: list[IntervalRecord] = field(default_factory=list)


class SparkplugSessionTracker:
    """Tracks Sparkplug B sessions and converts NDEATH/TTL gaps to COMM_LOSS_UNACCOUNTED."""

    def __init__(self, ttl_seconds: int = 180) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        self._ttl_seconds = ttl_seconds
        self._sessions: dict[tuple[str, str], _DeviceSession] = {}

    def apply(self, env: SparkplugEnvelope) -> TransitionResult:
        """Apply one validated envelope and return emitted intervals and current state."""
        session = self._sessions.setdefault((env.edge_node_id, env.device_id), _DeviceSession())
        ts = env.event_ts_utc

        if env.msg_type in (SparkplugMsgType.NBIRTH, SparkplugMsgType.DBIRTH):
            emitted = self._close_until(session, env, ts)
            session.active_bd_seq = env.bd_seq
            session.current_state = env.metrics.machine_state
            session.state_start_ts_utc = session.last_trusted_ts_utc = ts
            return TransitionResult(session.current_state, session.active_bd_seq, emitted_intervals=emitted)

        if env.msg_type == SparkplugMsgType.NDEATH and env.bd_seq < session.active_bd_seq:
            session.orphan_ndeath_count += 1
            return TransitionResult(session.current_state, session.active_bd_seq, ignored_orphan=True)

        if env.msg_type in (SparkplugMsgType.NDEATH, SparkplugMsgType.DDEATH):
            emitted = self._close_until(session, env, ts)
            session.current_state = MachineState.COMM_LOSS_UNACCOUNTED
            session.state_start_ts_utc = session.last_trusted_ts_utc = ts
            return TransitionResult(session.current_state, session.active_bd_seq, emitted_intervals=emitted)

        emitted_list: list[IntervalRecord] = []
        if session.last_trusted_ts_utc is not None:
            gap_sec = int((ts - session.last_trusted_ts_utc).total_seconds())
            if gap_sec > self._ttl_seconds:
                emitted_list.extend(self._close_until(session, env, session.last_trusted_ts_utc))
                gap_iv = IntervalRecord(
                    env.edge_node_id, env.device_id, session.active_bd_seq,
                    MachineState.COMM_LOSS_UNACCOUNTED, session.last_trusted_ts_utc, ts, gap_sec,
                )
                session.intervals.append(gap_iv)
                emitted_list.append(gap_iv)
                session.state_start_ts_utc = ts
                session.current_state = env.metrics.machine_state
            elif env.metrics.machine_state != session.current_state:
                emitted_list.extend(self._close_until(session, env, ts))
                session.current_state = env.metrics.machine_state
                session.state_start_ts_utc = ts
        else:
            session.current_state = env.metrics.machine_state
            session.state_start_ts_utc = ts

        session.last_trusted_ts_utc = ts
        return TransitionResult(session.current_state, session.active_bd_seq, emitted_intervals=tuple(emitted_list))

    @staticmethod
    def _close_until(session: _DeviceSession, env: SparkplugEnvelope, end_ts: datetime) -> tuple[IntervalRecord, ...]:
        if session.state_start_ts_utc is None or end_ts <= session.state_start_ts_utc:
            return ()
        rec = IntervalRecord(
            env.edge_node_id, env.device_id, session.active_bd_seq, session.current_state,
            session.state_start_ts_utc, end_ts, int((end_ts - session.state_start_ts_utc).total_seconds()),
        )
        session.intervals.append(rec)
        return (rec,)

    def get_orphan_ndeath_count(self, edge_node_id: str, device_id: str) -> int:
        """Return count of discarded stale NDEATH envelopes for a device."""
        session = self._sessions.get((edge_node_id, device_id))
        return session.orphan_ndeath_count if session else 0

    def get_intervals(self, edge_node_id: str, device_id: str) -> list[IntervalRecord]:
        """Return closed state intervals for a device."""
        session = self._sessions.get((edge_node_id, device_id))
        return list(session.intervals) if session else []
