"""ISO 22400-2 shift OEE decomposition, DQ_SPEED_ANOMALY transparency, and MTBF/MTTR."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShiftOeeMetrics:
    """Exact ISO 22400 shift time decomposition and KPIs."""

    total_shift_sec: int
    planned_down_sec: int
    planned_busy_sec: int
    operating_sec: int
    unplanned_down_sec: int
    comm_loss_unaccounted_sec: int
    good_count: int
    scrap_count: int
    rework_count: int
    produced_count: int
    ideal_cycle_time_sec: float
    availability: float | None
    performance_raw: float | None
    performance_capped_100: float | None
    dq_speed_anomaly: bool
    quality: float | None
    oee_raw: float | None
    teep: float | None


def compute_shift_oee(
    *,
    planned_down_sec: int,
    operating_sec: int,
    unplanned_down_sec: int,
    comm_loss_unaccounted_sec: int,
    good_count: int,
    scrap_count: int,
    rework_count: int,
    ideal_cycle_time_sec: float,
) -> ShiftOeeMetrics:
    """Compute ISO 22400-2 OEE without silently capping Performance > 1.0."""
    if min(planned_down_sec, operating_sec, unplanned_down_sec, comm_loss_unaccounted_sec) < 0:
        raise ValueError("Time durations must be non-negative.")
    if min(good_count, scrap_count, rework_count) < 0 or ideal_cycle_time_sec <= 0.0:
        raise ValueError("Counts must be non-negative and ideal_cycle_time_sec must be positive.")

    planned_busy_sec = operating_sec + unplanned_down_sec + comm_loss_unaccounted_sec
    total_shift_sec = planned_down_sec + planned_busy_sec
    produced_count = good_count + scrap_count + rework_count

    availability = (operating_sec / planned_busy_sec) if planned_busy_sec > 0 else None
    performance_raw = ((ideal_cycle_time_sec * produced_count) / operating_sec) if operating_sec > 0 else None
    dq_speed_anomaly = bool(performance_raw is not None and performance_raw > 1.0)
    performance_capped = min(performance_raw, 1.0) if performance_raw is not None else None
    quality = (good_count / produced_count) if produced_count > 0 else None

    oee_raw = (
        availability * performance_raw * quality
        if availability is not None and performance_raw is not None and quality is not None
        else None
    )
    teep = (oee_raw * (planned_busy_sec / total_shift_sec)) if (oee_raw is not None and total_shift_sec > 0) else None

    return ShiftOeeMetrics(
        total_shift_sec=total_shift_sec,
        planned_down_sec=planned_down_sec,
        planned_busy_sec=planned_busy_sec,
        operating_sec=operating_sec,
        unplanned_down_sec=unplanned_down_sec,
        comm_loss_unaccounted_sec=comm_loss_unaccounted_sec,
        good_count=good_count,
        scrap_count=scrap_count,
        rework_count=rework_count,
        produced_count=produced_count,
        ideal_cycle_time_sec=ideal_cycle_time_sec,
        availability=availability,
        performance_raw=performance_raw,
        performance_capped_100=performance_capped,
        dq_speed_anomaly=dq_speed_anomaly,
        quality=quality,
        oee_raw=oee_raw,
        teep=teep,
    )


def compute_mtbf_mttr(
    operating_sec: int,
    repair_sec: int,
    failure_count: int,
) -> tuple[float | None, float | None]:
    """Compute MTBF and MTTR in seconds (None when failure_count == 0)."""
    if failure_count <= 0:
        return None, None
    return operating_sec / failure_count, repair_sec / failure_count
