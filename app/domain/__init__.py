"""Pure exact-integer domain helpers for Indian Rupee (paise) math."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

PAISE_PER_RUPEE = 100
_NON_NUMERIC_RE = re.compile(r"[₹,\s]|(?i:rs\.?|inr)")


def parse_inr_to_paise(raw: str | int | float | None) -> int | None:
    """Parse values like '1,110', '991.76', '₹2,000', or 385 into exact positive/zero integer paise.

    Uses Decimal (never binary float) to avoid rounding drift.
    Returns None if the input cannot be parsed cleanly.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw * PAISE_PER_RUPEE
    if isinstance(raw, float):
        text = str(raw)
    else:
        text = str(raw).strip()
    if not text:
        return None
    cleaned = _NON_NUMERIC_RE.sub("", text).rstrip("/-")
    if not cleaned:
        return None
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    if dec < 0:
        return None
    paise = int((dec * PAISE_PER_RUPEE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return paise


def _indian_group(digits: str) -> str:
    if len(digits) <= 3:
        return digits
    last_three = digits[-3:]
    rest = digits[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last_three


def format_inr(paise: int, *, show_sign: bool = False, trim_zero_paise: bool = True) -> str:
    """Format integer paise using Indian digit grouping (e.g. ₹1,23,456 or ₹991.76)."""
    sign = ""
    if paise < 0:
        sign = "-"
    elif show_sign and paise > 0:
        sign = "+"
    abs_paise = abs(paise)
    rupees, rem = divmod(abs_paise, PAISE_PER_RUPEE)
    rupee_str = _indian_group(str(rupees))
    if trim_zero_paise and rem == 0:
        return f"{sign}₹{rupee_str}"
    return f"{sign}₹{rupee_str}.{rem:02d}"
