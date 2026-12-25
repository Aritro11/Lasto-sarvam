"""Smoke test script for Sarvam 105B, Saaras v4, and Document AI.

Usage (from C:\\Users\\KIIT0001\\Projects\\sarvam-yeh):
    uv run python scripts/smoke_sarvam.py
    uv run python scripts/smoke_sarvam.py --receipt path/to/screenshot.jpg
    uv run python scripts/smoke_sarvam.py --audio path/to/voice.wav
"""

from __future__ import annotations

import argparse
import asyncio
import json
import mimetypes
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT_DIR / ".env.local")
load_dotenv(ROOT_DIR / ".env")

from app.sarvam_client import (  # noqa: E402
    extract_payment_receipt,
    extract_structured_text,
    transcribe_voice_note,
)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, help="Optional path to a UPI screenshot or PDF")
    parser.add_argument("--audio", type=Path, help="Optional path to a short voice note")
    args = parser.parse_args()

    print("=== 1. Testing Sarvam 105B structured extraction ===")
    res_105b = await extract_structured_text(
        "aaj auto ka 60 diya aur canteen mein 120 chai-samosa",
        (
            "Extract expenses from the user message. Return ONLY valid JSON with key 'items' "
            "containing a list of objects with keys: item, amount_inr (number), category, "
            "payment_rail ('cash'|'upi'|'card'|'unknown'). Do not add prose."
        ),
    )
    print(json.dumps(res_105b, ensure_ascii=False, indent=2)[:2000])

    if args.audio:
        print("\n=== 2. Testing Saaras v4 transcription ===")
        mime = mimetypes.guess_type(args.audio.name)[0] or "audio/webm"
        res_stt = await transcribe_voice_note(args.audio.read_bytes(), args.audio.name, mime)
        print(json.dumps(res_stt, ensure_ascii=False, indent=2)[:2000])

    if args.receipt:
        print("\n=== 3. Testing Document AI Extract ===")
        mime = mimetypes.guess_type(args.receipt.name)[0] or "image/jpeg"
        res_doc = await extract_payment_receipt(args.receipt.read_bytes(), args.receipt.name, mime)
        print(json.dumps(res_doc, ensure_ascii=False, indent=2)[:4000])


if __name__ == "__main__":
    asyncio.run(main())
