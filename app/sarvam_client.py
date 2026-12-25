"""Thin async client for Sarvam AI APIs (Document AI, Saaras, Sarvam 105B).

API key is read exclusively from the SARVAM_API_KEY environment variable.
Never log keys or raw statement/receipt contents.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

BASE_URL = "https://api.sarvam.ai"

PAYMENT_RECEIPT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "amount_inr": {
            "type": "string",
            "description": "Exact transaction amount in INR (digits and optional decimals only, no currency symbol).",
        },
        "direction": {
            "type": "string",
            "description": "debit, credit, or unknown",
        },
        "payee_or_sender": {
            "type": "string",
            "description": "Merchant, recipient, or sender display name.",
        },
        "upi_id": {
            "type": "string",
            "description": "UPI VPA handle if visible (e.g. name@bank).",
        },
        "utr_or_ref": {
            "type": "string",
            "description": "12-digit UTR, RRN, or transaction reference ID if visible.",
        },
        "payment_date_time": {
            "type": "string",
            "description": "Date and time shown on the receipt.",
        },
        "status": {
            "type": "string",
            "description": "Payment status: paid, completed, pending, failed, or unknown.",
        },
        "source_account_hint": {
            "type": "string",
            "description": "Bank name and last digits of the debited/credited account or card if visible.",
        },
        "app_name": {
            "type": "string",
            "description": "Payment app name if visible (e.g. GPay, PhonePe, Paytm, BHIM).",
        },
    },
}

TERMINAL_JOB_STATES = {"completed", "partially_completed", "failed", "rejected"}


def get_api_key() -> str:
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if not key:
        raise RuntimeError("SARVAM_API_KEY is not set. Add it to .env.local.")
    return key


async def extract_payment_receipt(
    file_bytes: bytes,
    filename: str,
    content_type: str,
    *,
    poll_interval_sec: float = 2.0,
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    """Submit a payment screenshot or PDF to Sarvam Document AI Extract and poll until done."""
    headers = {"api-subscription-key": get_api_key()}
    started = time.monotonic()

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        submit_resp = await client.post(
            "/doc-ai/v1/job/extract",
            headers=headers,
            files={"file": (filename, file_bytes, content_type or "image/jpeg")},
            data={"schema": json.dumps(PAYMENT_RECEIPT_SCHEMA)},
        )
        if submit_resp.status_code >= 400:
            return {
                "ok": False,
                "stage": "submit",
                "status_code": submit_resp.status_code,
                "error": submit_resp.text[:800],
                "elapsed_sec": round(time.monotonic() - started, 2),
            }

        submit_data = submit_resp.json()
        job_id = submit_data.get("job_id")
        if not job_id:
            return {
                "ok": False,
                "stage": "submit",
                "error": "No job_id returned by Document AI.",
                "raw": submit_data,
                "elapsed_sec": round(time.monotonic() - started, 2),
            }

        last_status = str(submit_data.get("status", "pending")).lower()
        poll_count = 0
        while last_status not in TERMINAL_JOB_STATES:
            if time.monotonic() - started > timeout_sec:
                return {
                    "ok": False,
                    "stage": "poll_timeout",
                    "job_id": job_id,
                    "last_status": last_status,
                    "polls": poll_count,
                    "elapsed_sec": round(time.monotonic() - started, 2),
                }
            await _async_sleep(poll_interval_sec)
            poll_count += 1
            st_resp = await client.get(f"/doc-ai/v1/job/{job_id}/status", headers=headers)
            if st_resp.status_code >= 400:
                return {
                    "ok": False,
                    "stage": "status",
                    "job_id": job_id,
                    "status_code": st_resp.status_code,
                    "error": st_resp.text[:800],
                    "elapsed_sec": round(time.monotonic() - started, 2),
                }
            st_data = st_resp.json()
            last_status = str(st_data.get("status") or st_data.get("job_state") or "").lower()

        if last_status not in {"completed", "partially_completed"}:
            return {
                "ok": False,
                "stage": "terminal_non_success",
                "job_id": job_id,
                "status": last_status,
                "elapsed_sec": round(time.monotonic() - started, 2),
            }

        res_resp = await client.get(
            f"/doc-ai/v1/job/{job_id}/results",
            headers=headers,
            params={"format": "json"},
        )
        if res_resp.status_code >= 400:
            return {
                "ok": False,
                "stage": "results",
                "job_id": job_id,
                "status_code": res_resp.status_code,
                "error": res_resp.text[:800],
                "elapsed_sec": round(time.monotonic() - started, 2),
            }

        return {
            "ok": True,
            "job_id": job_id,
            "status": last_status,
            "polls": poll_count,
            "elapsed_sec": round(time.monotonic() - started, 2),
            "data": res_resp.json(),
        }


async def _async_sleep(seconds: float) -> None:
    import asyncio

    await asyncio.sleep(seconds)


def normalize_audio_mime(content_type: str | None) -> str:
    """Strip parameters like ';codecs=opus' so Sarvam STT accepts browser MediaRecorder uploads."""
    base = (content_type or "audio/webm").split(";", 1)[0].strip().lower()
    allowed = {
        "audio/mpeg", "audio/mp3", "audio/mpeg3", "audio/x-mpeg-3", "audio/x-mp3",
        "audio/wav", "audio/x-wav", "audio/wave", "audio/pcm_s16le", "audio/l16", "audio/raw",
        "application/octet-stream", "audio/aac", "audio/x-aac", "audio/aiff", "audio/x-aiff",
        "audio/ogg", "audio/opus", "audio/flac", "audio/x-flac",
        "audio/mp4", "audio/x-m4a", "audio/amr", "audio/x-ms-wma",
        "audio/webm", "video/webm",
    }
    return base if base in allowed else "audio/webm"


async def transcribe_voice_note(
    file_bytes: bytes,
    filename: str,
    content_type: str = "audio/webm",
    language_code: str = "unknown",
) -> dict[str, Any]:
    """Transcribe a short voice note using Sarvam Saaras v4."""
    headers = {"api-subscription-key": get_api_key()}
    started = time.monotonic()
    clean_mime = normalize_audio_mime(content_type)
    data = {"model": "saaras:v4", "mode": "transcribe"}
    if language_code and language_code != "unknown":
        data["language_code"] = language_code
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        resp = await client.post(
            "/speech-to-text",
            headers=headers,
            files={"file": (filename, file_bytes, clean_mime)},
            data=data,
        )
        elapsed = round(time.monotonic() - started, 2)
        if resp.status_code >= 400:
            return {"ok": False, "status_code": resp.status_code, "error": resp.text[:800], "elapsed_sec": elapsed}
        return {"ok": True, "elapsed_sec": elapsed, "data": resp.json()}


async def extract_structured_text(user_text: str, system_prompt: str) -> dict[str, Any]:
    """Call Sarvam 105B to extract structured JSON fields from text/transcripts."""
    headers = {
        "api-subscription-key": get_api_key(),
        "Content-Type": "application/json",
    }
    started = time.monotonic()
    payload = {
        "model": "sarvam-105b",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0.0,
    }
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        resp = await client.post("/v2/chat/completions", headers=headers, json=payload)
        elapsed = round(time.monotonic() - started, 2)
        if resp.status_code >= 400:
            return {"ok": False, "status_code": resp.status_code, "error": resp.text[:800], "elapsed_sec": elapsed}
        return {"ok": True, "elapsed_sec": elapsed, "data": resp.json()}
