"""Sarvam-powered extraction & statement import services for Lasto.

AI is used ONLY for perception & structured extraction:
- Document AI: UPI/card screenshots + PDF/image statements
- Saaras v4: Voice-note transcription
- Sarvam 105B: Structured fields from voice/typed text + goal summary from resolution line

Zero AI is ever used for arithmetic or 'Before you buy'.
"""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from app.domain import parse_inr_to_paise
from app.domain.parsing import extract_utr, parse_receipt_datetime
from app.sarvam_client import extract_structured_text, transcribe_voice_note

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_object(content: str) -> dict[str, Any] | None:
    text = content.strip()
    m = _JSON_BLOCK_RE.search(text)
    if m:
        text = m.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _read_chat_content(api_resp: dict[str, Any]) -> str:
    data = api_resp.get("data") or {}
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "")


async def parse_text_entries_with_105b(raw_text: str, *, fallback_date_iso: str) -> list[dict[str, Any]]:
    """Extract 1 or more structured transactions from a typed note or voice transcript."""
    system_prompt = (
        f"Today's date is {fallback_date_iso}. Extract every spend or received money item from the user text. "
        "Return ONLY valid JSON with key 'items' containing an array of objects with keys: "
        "payee (short string), amount_inr (string digits with optional decimal, no symbol), "
        "direction ('debit' or 'credit'), category ('Food'|'Transport'|'Bills'|'Shopping'|'Study'|'Health'|'Other'), "
        "rail ('upi'|'cash'|'card'|'upi_lite'|'unknown'), date_iso (YYYY-MM-DD). "
        "Do NOT include prose, advice, or probabilities."
    )
    resp = await extract_structured_text(raw_text, system_prompt)
    if not resp.get("ok"):
        return []
    content = _read_chat_content(resp)
    obj = _extract_json_object(content)
    if not obj or not isinstance(obj.get("items"), list):
        return []
    cleaned: list[dict[str, Any]] = []
    for item in obj["items"]:
        if not isinstance(item, dict):
            continue
        paise = parse_inr_to_paise(item.get("amount_inr"))
        if not paise or paise <= 0:
            continue
        direction = str(item.get("direction") or "debit").lower()
        if direction not in {"debit", "credit"}:
            direction = "debit"
        date_val = str(item.get("date_iso") or fallback_date_iso)
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_val):
            date_val = fallback_date_iso
        cleaned.append(
            {
                "payee": str(item.get("payee") or "Quick entry").strip()[:80],
                "amount_paise": paise,
                "direction": direction,
                "category": str(item.get("category") or "Other").strip()[:30],
                "rail": str(item.get("rail") or "unknown").strip().lower(),
                "date_iso": date_val,
            }
        )
    return cleaned


async def summarize_resolution_with_105b(resolution_text: str) -> str:
    """Turn a user's one-line resolution into a short, neutral goal label using Sarvam 105B."""
    clean = resolution_text.strip()
    if not clean:
        return ""
    system_prompt = (
        "Summarize the user's one-line money resolution into a concise neutral goal label of 4 to 9 words. "
        "Return ONLY valid JSON: {\"goal\": \"...\"}. No advice, no exclamation marks, no extra keys."
    )
    resp = await extract_structured_text(clean, system_prompt)
    if not resp.get("ok"):
        return clean[:80]
    obj = _extract_json_object(_read_chat_content(resp))
    goal = str((obj or {}).get("goal") or "").strip()
    return goal[:80] if goal else clean[:80]


async def transcribe_and_extract_voice(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    *,
    fallback_date_iso: str,
) -> dict[str, Any]:
    """Run Saaras v4 STT -> Sarvam 105B structured extraction."""
    stt = await transcribe_voice_note(audio_bytes, filename, content_type)
    if not stt.get("ok"):
        return {"ok": False, "stage": "saaras", "error": stt.get("error", "Transcription failed"), "transcript": ""}
    data = stt.get("data") or {}
    transcript = str(data.get("transcript") or data.get("text") or "").strip()
    if not transcript:
        return {"ok": False, "stage": "saaras_empty", "error": "No speech detected.", "transcript": ""}
    items = await parse_text_entries_with_105b(transcript, fallback_date_iso=fallback_date_iso)
    return {
        "ok": True,
        "transcript": transcript,
        "stt_elapsed_sec": stt.get("elapsed_sec"),
        "items": items,
    }


def parse_csv_statement(raw_bytes: bytes, *, fallback_date_iso: str) -> list[dict[str, Any]]:
    """Deterministic local CSV bank/card statement parser (instant, zero API cost).

    Handles common Indian bank CSV headers (Date, Narration/Description, Debit/Withdrawal, Credit/Deposit, Amount).
    Extracts 12-digit UTR/RRN from narration strings for exact deduplication.
    """
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []

    def _find_col(keywords: tuple[str, ...]) -> str | None:
        for col in reader.fieldnames or []:
            low = col.strip().lower()
            if any(k in low for k in keywords):
                return col
        return None

    date_col = _find_col(("date", "txn"))
    desc_col = _find_col(("narration", "description", "particular", "remarks", "merchant", "payee"))
    debit_col = _find_col(("debit", "withdrawal", "dr", "spent"))
    credit_col = _find_col(("credit", "deposit", "cr", "received"))
    amt_col = _find_col(("amount",))
    utr_col = _find_col(("utr", "rrn", "ref", "chq"))

    parsed: list[dict[str, Any]] = []
    for row in reader:
        if not row:
            continue
        desc = str(row.get(desc_col) or "").strip() if desc_col else ""
        date_raw = str(row.get(date_col) or "").strip() if date_col else ""
        date_iso = parse_receipt_datetime(date_raw, fallback_date_iso=fallback_date_iso)
        utr = extract_utr(str(row.get(utr_col) or "")) if utr_col else None
        if not utr:
            utr = extract_utr(desc)

        debit_p = parse_inr_to_paise(row.get(debit_col)) if debit_col else None
        credit_p = parse_inr_to_paise(row.get(credit_col)) if credit_col else None

        amount_paise: int | None = None
        direction = "debit"
        if debit_p and debit_p > 0:
            amount_paise = debit_p
            direction = "debit"
        elif credit_p and credit_p > 0:
            amount_paise = credit_p
            direction = "credit"
        elif amt_col:
            raw_amt = str(row.get(amt_col) or "").strip()
            if raw_amt.startswith("-"):
                amount_paise = parse_inr_to_paise(raw_amt[1:])
                direction = "debit"
            elif raw_amt.startswith("+"):
                amount_paise = parse_inr_to_paise(raw_amt[1:])
                direction = "credit"
            else:
                amount_paise = parse_inr_to_paise(raw_amt)
                direction = "debit"

        if not amount_paise or amount_paise <= 0:
            continue
        parsed.append(
            {
                "date_iso": date_iso,
                "amount_paise": amount_paise,
                "direction": direction,
                "payee": (desc or "Statement entry")[:100],
                "utr": utr,
                "raw_note": desc[:200],
            }
        )
    return parsed
