# Lasto

**Make your money last.**  
A minimal, mobile-first PWA built with **Python + FastAPI + SQLite** and **Sarvam AI** for Track 3 (*Save More Money*) of the Sarvam Year-End Hackathon.

---

## Core Ideas

- **One fixed daily number (`Safe today`):** Calculated every morning from pooled spending accounts minus user-chosen `Set aside` and unbilled credit card spends. Mid-day spending shows `₹X over` instead of shifting today's baseline; tomorrow adjusts cleanly.
- **No AI in arithmetic:** Every rupee, pool balance, reconciliation gap, and `Buy?` comparison uses exact integer `paise` math in pure Python (`app/domain/`).
- **Capture across UPI, cards & cash:**
  - Share payment screenshots directly from Android UPI apps (`Navi`, `PhonePe`, `GPay`, `Paytm`, `Slice` verified via Web Share Target) or upload screenshots/PDFs (works for `BHIM` too).
  - Record Hindi/Hinglish/English/regional voice notes (`MediaRecorder`).
  - Quick typed notes (`chai 20, auto 60`).
  - Bank/card CSV import backstop with **strict UTR-only auto-deduplication** (asks before merging non-UTR amount/date matches).
- **Honest trust & multi-account rules:**
  - `Money accounted for` displays `Pending check` until the first balance check or statement import.
  - Self-transfers, credit card bill payments, and UPI Lite top-ups are treated as transfers (not double-counted spending).
  - Newly discovered accounts ask once: *Spending / Savings / Card / UPI Lite*.
- **Weekly Review (`Balances` · `Promise` · `Worth it?`):** Update one figure per spending account, check oldest balance age, rate expenses, and mark one weekly promise (`Kept` / `Partial` / `Missed`).

---

## Sarvam AI Products Used

| Product | Role in Lasto |
| :--- | :--- |
| **Document AI** (`Sarvam Vision`) | Extracts amount, direction, payee, UPI ID, 12-digit UTR, date, status, and account hint from shared/uploaded payment screenshots and PDFs. |
| **Saaras v4** | Transcribes short voice notes in Hindi, Hinglish, English, and other Indian languages. |
| **Sarvam 105B** | Extracts structured transaction items from voice transcripts and typed notes, and turns the user's one-line resolution into a short goal label. |

*(Zero AI is used in `Buy?` or any financial arithmetic.)*

---

## Local Setup

Requires Python `3.11+` and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env.local
# Add your SARVAM_API_KEY inside .env.local (never commit it)
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000` and tap **Try Live Demo** to explore with realistic sample data, or set up your own profile.

### Run Tests

```bash
uv run pytest -v
```

### Test Sarvam APIs from CLI

```bash
uv run python scripts/smoke_sarvam.py
uv run python scripts/smoke_sarvam.py --receipt path/to/screenshot.jpg
uv run python scripts/smoke_sarvam.py --audio path/to/note.wav
```

### Android Share Target (PWA)

Web Share Target requires HTTPS and installing the app via Chrome (**⋮ → Install app**). For local testing, expose port `8000` with Cloudflare quick tunnel:

```bash
cloudflared tunnel --url http://127.0.0.1:8000
```

---

## Project Layout

```text
app/
  domain/          # Pure exact-paise math, parsing, dedupe, transfer rules
  db.py            # SQLite schema & daily snapshot lock
  demo_seed.py     # Labelled Demo Mode seed
  sarvam_client.py # Thin async client (Document AI, Saaras v4, Sarvam 105B)
  services.py      # Extraction orchestration + deterministic CSV parser
  ui.py            # Design system, SVG radial gauge, trust ring, UPI avatars
  main.py          # FastAPI routes & PWA endpoints
scripts/
  smoke_sarvam.py  # Quick CLI smoke test
tests/
  test_domain.py
  test_integration.py
```

---

## Privacy & Security Notes

- `SARVAM_API_KEY` stays strictly server-side in `.env.local` (git-ignored).
- Local SQLite databases and uploaded receipts live under `data/` (git-ignored).
- No financial accounts are linked automatically; no investment advice or ranking language is generated.
