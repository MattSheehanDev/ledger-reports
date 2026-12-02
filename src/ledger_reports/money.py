"""Decimal helpers for dollar amounts."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
HUNDREDTH = Decimal("0.0001")


def D(value: object) -> Decimal:
    return Decimal(str(value).replace(",", "").replace("$", ""))


def money(value: object) -> Decimal:
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal | None) -> str:
    if value is None:
        return "n/a"
    quantized = money(value)
    body = f"${abs(quantized):,.2f}"
    if quantized < 0:
        return f"-{body}"
    return body


def fmt_pct(fraction: Decimal | None) -> str:
    """Format a fraction (0.0385) as a percent (3.85%)."""
    if fraction is None:
        return "n/a"
    percent = (fraction * Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)
    return f"{percent}%"


def fmt_shares(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text
