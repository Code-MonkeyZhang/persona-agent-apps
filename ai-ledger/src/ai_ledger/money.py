"""
Money parsing and formatting ported from the reference app.

Amounts live as integer minor units so no floating point error can reach the
ledger. Text formats follow the zh_CN locale of the original.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

INT64_MAX = 2**63 - 1
_CENT = Decimal("0.01")

# Order matters: the two-character tokens must go before their one-character tails.
_STRIP_TOKENS = ("¥", "￥", "元", "块钱", "块", ",")


def minor_units(raw: object) -> int:
    """Turn user or Agent supplied amount text into integer minor units."""
    if isinstance(raw, bool):
        raise ValueError("金额格式不正确")
    text = repr(raw) if isinstance(raw, (int, float)) else str(raw)
    cleaned = text.strip()
    for token in _STRIP_TOKENS:
        cleaned = cleaned.replace(token, "")
    cleaned = cleaned.strip()
    if not cleaned:
        raise ValueError("请输入金额")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("金额格式不正确")
    if not value.is_finite():
        raise ValueError("金额格式不正确")
    if value <= 0:
        raise ValueError("金额必须大于 0")
    try:
        rounded = value.quantize(_CENT, rounding=ROUND_HALF_UP)
        minor = rounded * 100
    except InvalidOperation:
        # Quantizing raises instead of rounding once the result exceeds the decimal precision.
        raise ValueError("金额超出可记账范围")
    if rounded != value:
        raise ValueError("人民币金额最多保留两位小数")
    if minor != minor.to_integral_value() or minor > INT64_MAX:
        raise ValueError("金额超出可记账范围")
    return int(minor)


def decimal_string(minor: int) -> str:
    """Plain decimal without trailing zeros, used by the editor and exports."""
    return format((Decimal(minor) / 100).normalize(), "f")


def formatted(minor: int, signed: str | None = None) -> str:
    """Grouped amount, two decimals only when they are not zero.

    signed takes a kind: expense gets a leading minus, income a leading plus.
    """
    value = Decimal(minor) / 100
    body = format(value, ",") if minor % 100 == 0 else format(value.quantize(_CENT), ",")
    return {"expense": "−", "income": "+"}.get(signed or "", "") + body


def currency(minor: int) -> str:
    """Grouped amount with the yuan sign and two decimals."""
    return "¥" + format((Decimal(minor) / 100).quantize(_CENT), ",")
