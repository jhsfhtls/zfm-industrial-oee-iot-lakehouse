"""ZFM domain rules: Amazon fluvial safety stock (POP_B_117) and Suframa PIN 120d/PPB (POP_B_119)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from zfm_industrial_oee.domain.decimal_utils import to_decimal_18_4

_CLAWBACK_PENALTY_FACTOR = Decimal("1.3000")


@dataclass(frozen=True)
class FluvialStockAssessment:
    """Drought-adjusted lead time, dynamic safety stock, and line starvation risk."""

    regime: str
    drought_adjusted_lead_time_days: int
    lead_time_stddev_days: float
    ss_dynamic_units: int
    rop_units: int
    days_of_cover: float
    risk_status: str


@dataclass(frozen=True)
class PinPpbAuditResult:
    """Suframa 120-day PIN countdown, tax clawback exposure, and PPB/scrap compliance."""

    days_elapsed: int
    days_remaining_120d: int
    pin_risk_status: str
    tax_clawback_exposure_brl: Decimal
    ppb_stage_verified: bool
    scrap_tolerance_ok: bool


def compute_fluvial_safety_stock(
    *,
    daily_avg: float,
    daily_stddev: float,
    manaus_river_level_m: float,
    warehouse_stock_units: int,
    service_level_z: float = 2.33,
) -> FluvialStockAssessment:
    """Compute drought-adjusted lead time and dynamic safety stock per POP_B_117."""
    if daily_avg <= 0.0 or daily_stddev < 0.0 or warehouse_stock_units < 0:
        raise ValueError("Invalid demand or inventory parameters.")

    if manaus_river_level_m < 14.0:
        lt_days, sigma_lt, regime = 46, 7.0, "ESTIAGEM_SEVERA"
    elif manaus_river_level_m < 16.0:
        lt_days, sigma_lt, regime = 38, 5.0, "ESTIAGEM_CRITICA"
    else:
        lt_days, sigma_lt, regime = 16, 2.0, "CHEIA_NORMAL"

    variance = (lt_days * (daily_stddev**2)) + ((daily_avg**2) * (sigma_lt**2))
    ss_dynamic = math.ceil(service_level_z * math.sqrt(variance))
    rop_units = math.ceil(daily_avg * lt_days + ss_dynamic)
    days_of_cover = round(warehouse_stock_units / daily_avg, 2)

    if warehouse_stock_units < ss_dynamic:
        risk_status = "CRITICAL_STARVATION_RISK"
    elif warehouse_stock_units < rop_units:
        risk_status = "LINE_STARVATION_RISK"
    else:
        risk_status = "SAFE"

    return FluvialStockAssessment(
        regime=regime,
        drought_adjusted_lead_time_days=lt_days,
        lead_time_stddev_days=sigma_lt,
        ss_dynamic_units=ss_dynamic,
        rop_units=rop_units,
        days_of_cover=days_of_cover,
        risk_status=risk_status,
    )


def evaluate_suframa_pin_ppb(
    *,
    nfe_issue_date: date,
    as_of_date: date,
    pin_status: str,
    icms_exempt_brl: Decimal | int | str,
    ipi_exempt_brl: Decimal | int | str,
    pis_cofins_exempt_brl: Decimal | int | str,
    observed_ppb_stages: set[str],
    required_ppb_stages: set[str],
    scrap_qty: int,
    consumed_bom_qty: int,
    max_scrap_tolerance_ratio: Decimal | str,
) -> PinPpbAuditResult:
    """Evaluate 120-day Suframa PIN deadline, DECIMAL(18,4) exposure, PPB stages, and scrap."""
    if consumed_bom_qty <= 0 or scrap_qty < 0:
        raise ValueError("consumed_bom_qty must be positive and scrap_qty non-negative.")

    days_elapsed = (as_of_date - nfe_issue_date).days
    days_remaining = 120 - days_elapsed
    normalized_status = pin_status.strip().upper()

    if normalized_status == "PIN_INTERNADO":
        pin_risk = "INTERNADO_OK"
    elif days_remaining < 0:
        pin_risk = "EXPIRED_GLOSA_RISK"
    elif days_remaining < 15:
        pin_risk = "CRITICAL_LT_15D"
    elif days_remaining < 30:
        pin_risk = "WARN_LT_30D"
    else:
        pin_risk = "IN_WINDOW_OK"

    if pin_risk == "INTERNADO_OK":
        exposure = Decimal("0.0000")
    else:
        suspended_total = (
            to_decimal_18_4(icms_exempt_brl)
            + to_decimal_18_4(ipi_exempt_brl)
            + to_decimal_18_4(pis_cofins_exempt_brl)
        )
        exposure = to_decimal_18_4(suspended_total * _CLAWBACK_PENALTY_FACTOR)

    ppb_ok = bool(required_ppb_stages) and required_ppb_stages.issubset(observed_ppb_stages)
    max_ratio = to_decimal_18_4(max_scrap_tolerance_ratio)
    actual_ratio = to_decimal_18_4(Decimal(scrap_qty) / Decimal(consumed_bom_qty))
    scrap_ok = actual_ratio <= max_ratio

    return PinPpbAuditResult(
        days_elapsed=days_elapsed,
        days_remaining_120d=days_remaining,
        pin_risk_status=pin_risk,
        tax_clawback_exposure_brl=exposure,
        ppb_stage_verified=ppb_ok,
        scrap_tolerance_ok=scrap_ok,
    )
