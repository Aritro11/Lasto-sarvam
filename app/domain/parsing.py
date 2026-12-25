"""Normalizers for real UPI screenshots (Navi, PhonePe, GPay, Paytm, Slice) and bank CSV narrations."""

from __future__ import annotations

from datetime import datetime
import re

_UTR_RE = re.compile(r"\b(\d{12})\b")
_LAST4_RE = re.compile(r"(\d{4})\s*$")
_LAST4_ANY_RE = re.compile(r"(?:xx|x+|\*|-|\s)(\d{4})(?:\b|$)", re.IGNORECASE)

_BANK_ALIASES = {
    "state bank of india": "sbi",
    "sbi": "sbi",
    "hdfc bank": "hdfc",
    "hdfc": "hdfc",
    "icici bank": "icici",
    "icici": "icici",
    "axis bank": "axis",
    "axis": "axis",
    "kotak": "kotak",
    "punjab national bank": "pnb",
    "pnb": "pnb",
    "slice": "slice",
    "federal bank": "federal",
    "canara": "canara",
    "bob": "bob",
    "bank of baroda": "bob",
    "upi lite": "upi_lite",
}

_DATE_FORMATS = (
    "%d %b %Y, %I:%M %p",       # 24 Dec 2026, 5:04 PM / 14 Dec 2026, 12:41 pm
    "%I:%M %p, %d %b %Y",       # 02:28 PM, 25 Jul 2026
    "%d %b '%y, %I:%M %p",      # 19 Dec '26, 10:20 pm
    "%I:%M %p on %d %b %Y",     # 06:25 pm on 12 Dec 2026
    "%d %B %Y, %I:%M %p",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y-%m-%d",
)


def extract_utr(text: str | None) -> str | None:
    """Extract a 12-digit UTR/RRN from a field or bank CSV narration string."""
    if not text:
        return None
    m = _UTR_RE.search(str(text))
    return m.group(1) if m else None


def normalize_account_key(hint: str | None) -> str | None:
    """Normalize 'State Bank Of India - 1969', 'State Bank of India 1969', etc. to 'sbi-1969'."""
    if not hint:
        return None
    raw = str(hint).strip()
    if not raw:
        return None
    lower = raw.lower()
    bank_code = None
    for phrase, code in _BANK_ALIASES.items():
        if phrase in lower:
            bank_code = code
            break
    last4_match = _LAST4_RE.search(raw) or _LAST4_ANY_RE.search(raw)
    last4 = last4_match.group(1) if last4_match else None
    is_cc = bool(re.search(r"\b(cc|credit\s*card)\b", lower))

    if bank_code and last4:
        return f"{bank_code}-cc-{last4}" if is_cc else f"{bank_code}-{last4}"
    if bank_code:
        return f"{bank_code}-cc" if is_cc else bank_code
    if last4:
        return f"acct-{last4}"
    slug = re.sub(r"[^a-z0-9]+", "-", lower).strip("-")
    return slug[:32] or None


def infer_account_type_hint(hint: str | None) -> str:
    """Best-effort type hint for a newly discovered account; user always confirms spending vs savings."""
    if not hint:
        return "spending"
    lower = hint.lower()
    if "upi lite" in lower or "upilite" in lower:
        return "upi_lite_pocket"
    if re.search(r"\b(cc|credit\s*card)\b", lower):
        return "credit_card"
    return "spending"


def normalize_status(raw: str | None) -> str:
    """Normalize varied app status strings ('Paid Successfully', 'Completed', 'SUCCESSFUL')."""
    if not raw:
        return "unknown"
    lower = raw.strip().lower()
    if any(tok in lower for tok in ("fail", "declin", "reject", "cancel")):
        return "failed"
    if any(tok in lower for tok in ("pend", "process", "initiat")):
        return "pending"
    if any(tok in lower for tok in ("success", "paid", "complet")):
        return "completed"
    return "unknown"


def parse_receipt_datetime(raw: str | None, *, fallback_date_iso: str) -> str:
    """Convert observed receipt date strings into YYYY-MM-DD."""
    if not raw:
        return fallback_date_iso
    cleaned = re.sub(r"\s+", " ", raw.strip())
    # Normalize lowercase am/pm so strptime handles it uniformly
    cleaned_upper = re.sub(r"\b(am|pm)\b", lambda m: m.group(1).upper(), cleaned, flags=re.IGNORECASE)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned_upper, fmt).date().isoformat()
        except ValueError:
            continue
    return fallback_date_iso
