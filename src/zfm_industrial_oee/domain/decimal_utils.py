"""Deterministic DECIMAL(18,4) arithmetic with ROUND_HALF_EVEN and zero float coercion."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

DECIMAL_QUANT = Decimal("0.0001")
_MAX_ABS_VALUE = Decimal("99999999999999.9999")


def to_decimal_18_4(value: Decimal | int | str) -> Decimal:
    """Convert int, str, or Decimal to quantized DECIMAL(18,4), rejecting float/bool."""
    if isinstance(value, bool | float):
        raise TypeError(f"Binary float/bool prohibited in financial DECIMAL(18,4): {type(value).__name__}")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal input: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Non-finite decimal input prohibited: {value!r}")
    quantized = dec.quantize(DECIMAL_QUANT, rounding=ROUND_HALF_EVEN)
    if abs(quantized) > _MAX_ABS_VALUE:
        raise ValueError(f"Value exceeds DECIMAL(18,4) bounds: {quantized}")
    return quantized


def compute_energy_cost_brl(
    kwh_delta: Decimal | int | str,
    brl_per_kwh: Decimal | int | str,
    good_count: int,
) -> tuple[Decimal, Decimal | None]:
    """Compute exact energy_cost_brl and energy_cost_per_good_unit_brl in DECIMAL(18,4)."""
    kwh = to_decimal_18_4(kwh_delta)
    tariff = to_decimal_18_4(brl_per_kwh)
    if kwh < Decimal("0") or tariff < Decimal("0"):
        raise ValueError("Energy consumption and tariff must be non-negative.")
    total_cost = to_decimal_18_4(kwh * tariff)
    if good_count <= 0:
        return total_cost, None
    unit_cost = to_decimal_18_4(total_cost / Decimal(good_count))
    return total_cost, unit_cost
