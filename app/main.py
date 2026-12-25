"""Lasto — Track 3 (Save More Money) FastAPI PWA.

Three Sarvam AI products:
1. Document AI (Sarvam Vision) — shared/uploaded UPI & card screenshots + PDFs
2. Saaras v4 — voice-note transcription in Hindi/Hinglish/English/regional languages
3. Sarvam 105B — structured field extraction from voice/typed notes + resolution summary

Zero AI is used in 'Before you buy' or any balance/daily arithmetic.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta
import json
import os
from pathlib import Path
from typing import Any
import uuid

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from app.db import (
    UPLOADS_DIR,
    _now_iso,
    ensure_account,
    get_active_profile,
    get_conn,
    get_money_accounted_for,
    get_or_lock_today_snapshot,
    get_week_start_iso,
    init_db,
    record_transaction,
    set_active_profile_id,
    today_iso,
)
from app.demo_seed import create_demo_profile
from app.domain import format_inr, parse_inr_to_paise
from app.domain.daily_budget import format_before_you_buy
from app.domain.parsing import (
    extract_utr,
    infer_account_type_hint,
    normalize_account_key,
    normalize_status,
    parse_receipt_datetime,
)
from app.sarvam_client import extract_payment_receipt
from app.services import (
    parse_csv_statement,
    parse_text_entries_with_105b,
    summarize_resolution_with_105b,
    transcribe_and_extract_voice,
)
from app.ui import LOGO_SVG, e, render_mini_ring, render_page, render_radial_gauge, upi_row_avatar

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env.local")
load_dotenv(ROOT_DIR / ".env")

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_MIME_PREFIXES = ("image/",)
ALLOWED_EXACT_MIMES = {"application/pdf"}

app = FastAPI(title="Lasto")
init_db()


def _sarvam_configured() -> bool:
    return bool(os.getenv("SARVAM_API_KEY", "").strip())


def _safe_ext(filename: str, content_type: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".pdf"}:
        return ext
    if content_type == "image/png":
        return ".png"
    if content_type == "image/webp":
        return ".webp"
    if content_type == "application/pdf":
        return ".pdf"
    return ".jpg"


def _status_class(status: str) -> str:
    if status == "parsed":
        return "ok"
    if status in {"processing", "skipped_no_key"}:
        return "warn"
    if status == "error":
        return "err"
    return ""


def _status_label(status: str) -> str:
    return {
        "parsed": "Parsed",
        "processing": "Parsing…",
        "skipped_no_key": "No key",
        "text_only": "Text",
        "error": "Error",
    }.get(status, status)


def _topbar(right_html: str = "") -> str:
    return f"""
    <header class="topbar anim">
      <a href="/" class="brand">
        <span class="brand-icon">{LOGO_SVG}</span>
        <span class="brand-title">Lasto</span>
      </a>
      {right_html}
    </header>"""


def _user_avatar_link(name: str) -> str:
    initial = (name or "U").strip()[:1].upper() or "U"
    return f'<a href="/onboarding" class="avatar-btn" aria-label="Profile">{e(initial)}</a>'


def _friendly_date(iso: str) -> str:
    today = date.today()
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    if d == today:
        return "Today"
    if d == today - timedelta(days=1):
        return "Yesterday"
    return d.strftime("%d %b")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "app": "lasto", "sarvam_key_configured": _sarvam_configured()}


@app.get("/manifest.webmanifest")
async def manifest() -> Response:
    data = {
        "name": "Lasto — Safe to spend today",
        "short_name": "Lasto",
        "description": "Know what is safe to spend today and make your money last.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#08080A",
        "theme_color": "#08080A",
        "icons": [
            {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        ],
        "share_target": {
            "action": "/share-target",
            "method": "POST",
            "enctype": "multipart/form-data",
            "params": {
                "title": "title",
                "text": "text",
                "files": [
                    {
                        "name": "media",
                        "accept": [
                            "image/png",
                            "image/jpeg",
                            "image/jpg",
                            "image/webp",
                            "image/*",
                            "application/pdf",
                        ],
                    }
                ],
            },
        },
    }
    return JSONResponse(content=data, media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker() -> Response:
    js = """self.addEventListener("install", (event) => {
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener("fetch", (event) => {
  // Pass-through: keeps POST /share-target going straight to FastAPI.
});
"""
    return Response(
        content=js,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/static/{filename}")
async def static_file(filename: str) -> FileResponse:
    target = (STATIC_DIR / filename).resolve()
    if target.parent != STATIC_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(target)


# ---------------------------------------------------------------------------
# Onboarding (Compact Header + Open-Canvas Sections)
# ---------------------------------------------------------------------------

@app.get("/onboarding", response_class=HTMLResponse)
async def onboarding_page() -> HTMLResponse:
    default_next = (date.today() + timedelta(days=15)).isoformat()
    body = f"""
    <section class="anim d1" style="padding:8px 0 2px;">
      <div style="display:flex;align-items:center;gap:10px;">
        <span class="brand-icon" style="width:32px;height:32px;border-radius:10px;">{LOGO_SVG}</span>
        <div>
          <h1 style="font-size:21px;margin:0;letter-spacing:-0.03em;">Lasto</h1>
          <div class="micro">Make your money last.</div>
        </div>
      </div>
      <div class="inline-feats">
        <span>Daily arc</span><span class="feat-dot"></span>
        <span>Receipt &amp; voice</span><span class="feat-dot"></span>
        <span>Zero-AI Buy?</span>
      </div>
      <form action="/demo/start" method="post">
        <button type="submit">Try Live Demo</button>
      </form>
      <div class="micro" style="text-align:center;margin-top:6px;">Sample data · resets anytime</div>
    </section>

    <div class="or-line anim d2">or set up</div>

    <form action="/onboarding" method="post" class="anim d3">
      <div class="form-section" style="padding-top:4px;">
        <div class="form-kicker">About you</div>
        <div class="field">
          <label for="user_name">Name</label>
          <input id="user_name" name="user_name" type="text" placeholder="Flags self-transfers" required>
        </div>
        <div class="field">
          <label for="income_pattern">Income pattern</label>
          <select id="income_pattern" name="income_pattern" required>
            <option value="fixed_date">Fixed date (salary)</option>
            <option value="lump_sum">Lump sum (allowance / scholarship)</option>
            <option value="irregular">Irregular (freelance / gigs)</option>
            <option value="mixed">Mixed</option>
          </select>
        </div>
      </div>

      <div class="form-section">
        <div class="form-kicker">2027 Goal</div>
        <div class="field">
          <label for="main_problem">Main focus</label>
          <select id="main_problem" name="main_problem">
            <option value="Small daily spends">Small daily spends</option>
            <option value="Running short early">Running short early</option>
            <option value="Impulse buys">Impulse buys</option>
            <option value="Missing cash & UPI">Missing cash &amp; UPI</option>
          </select>
        </div>
        <div class="field">
          <label for="resolution_text">One-line resolution</label>
          <input id="resolution_text" name="resolution_text" type="text" placeholder="End each month with ₹3,000 left" required>
        </div>
      </div>

      <div class="form-section">
        <div class="form-kicker">Starting numbers</div>
        <div class="grid-2 field">
          <div>
            <label for="starting_balance">Spending (₹)</label>
            <input id="starting_balance" name="starting_balance" type="text" inputmode="decimal" class="mono" placeholder="9000" required>
          </div>
          <div>
            <label for="next_inflow_date">Next inflow</label>
            <input id="next_inflow_date" name="next_inflow_date" type="date" class="mono" value="{e(default_next)}" required>
          </div>
        </div>
        <div class="field">
          <label for="set_aside">Set aside (₹, optional)</label>
          <input id="set_aside" name="set_aside" type="text" inputmode="decimal" class="mono" placeholder="0">
        </div>
        <button type="submit" style="margin-top:16px;">Start</button>
      </div>
    </form>
    """
    return render_page("Lasto — Setup", body, show_nav=False)


@app.post("/demo/start")
async def start_demo() -> RedirectResponse:
    with get_conn() as conn:
        create_demo_profile(conn)
    return RedirectResponse(url="/?msg=demo_ready", status_code=303)


@app.post("/onboarding")
async def submit_onboarding(
    user_name: str = Form(...),
    income_pattern: str = Form(...),
    main_problem: str = Form(...),
    resolution_text: str = Form(...),
    starting_balance: str = Form(...),
    next_inflow_date: str = Form(...),
    set_aside: str = Form(default="0"),
) -> RedirectResponse:
    bal_paise = parse_inr_to_paise(starting_balance)
    if bal_paise is None:
        raise HTTPException(status_code=400, detail="Enter a valid starting balance.")
    aside_paise = parse_inr_to_paise(set_aside) or 0
    goal_summary = resolution_text.strip()[:80]
    if _sarvam_configured():
        goal_summary = await summarize_resolution_with_105b(resolution_text)

    profile_id = "usr-" + uuid.uuid4().hex[:8]
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO profiles
            (id, is_demo, user_name, income_pattern, main_problem, resolution_text,
             resolution_goal_summary, next_inflow_date, cycle_days, set_aside_paise,
             opening_baseline_balance_paise, last_balance_checked_at, created_at)
            VALUES (?, 0, ?, ?, ?, ?, ?, ?, 30, ?, NULL, NULL, ?)
            """,
            (
                profile_id,
                user_name.strip()[:80],
                income_pattern,
                main_problem.strip()[:120],
                resolution_text.strip()[:200],
                goal_summary,
                next_inflow_date,
                aside_paise,
                _now_iso(),
            ),
        )
        conn.execute(
            """
            INSERT INTO accounts(id, profile_id, key_hint, display_name, account_type, balance_paise, balance_checked_at, needs_classification)
            VALUES (?, ?, 'primary', 'Main Account', 'spending', ?, ?, 0)
            """,
            (f"{profile_id}-main", profile_id, bal_paise, today_iso()),
        )
        set_active_profile_id(conn, profile_id)
        conn.commit()
    return RedirectResponse(url="/", status_code=303)


# ---------------------------------------------------------------------------
# Home (Open-Canvas Gauge + Linked Metrics + Flat Grouped Reviews + UPI Ledger)
# ---------------------------------------------------------------------------

def _render_grouped_reviews(accounts: list[Any], review_txs: list[Any]) -> str:
    new_accts = [a for a in accounts if int(a["needs_classification"])]
    dupes = [t for t in review_txs if t["needs_review_reason"] == "possible_duplicate"]
    self_txs = [t for t in review_txs if t["needs_review_reason"] == "possible_self_transfer"]
    inflows = [t for t in review_txs if t["needs_review_reason"] == "confirm_income_save_first"]

    total = len(new_accts) + len(dupes) + len(self_txs) + len(inflows)
    if total == 0:
        return ""

    parts: list[str] = [f'<div class="section-head"><h2 class="section-title">Needs review</h2><span class="micro mono">{total}</span></div>']

    if new_accts:
        parts.append(f'<div class="sub-group-label"><span>Accounts</span><span class="mono">{len(new_accts)}</span></div>')
        for a in new_accts:
            parts.append(
                f"""<div class="open-row">
                  <div class="open-row-top"><strong>{e(a['display_name'])}</strong><span class="micro">Spending or savings?</span></div>
                  <div class="chip-row">
                    <form class="inline" action="/accounts/{e(a['id'])}/classify" method="post">
                      <input type="hidden" name="account_type" value="spending">
                      <button type="submit" class="btn-chip primary">Spending</button>
                    </form>
                    <form class="inline" action="/accounts/{e(a['id'])}/classify" method="post">
                      <input type="hidden" name="account_type" value="savings">
                      <button type="submit" class="btn-chip">Savings</button>
                    </form>
                    <form class="inline" action="/accounts/{e(a['id'])}/classify" method="post">
                      <input type="hidden" name="account_type" value="credit_card">
                      <button type="submit" class="btn-chip">Card</button>
                    </form>
                    <form class="inline" action="/accounts/{e(a['id'])}/classify" method="post">
                      <input type="hidden" name="account_type" value="upi_lite_pocket">
                      <button type="submit" class="btn-chip">UPI Lite</button>
                    </form>
                  </div>
                </div>"""
            )

    if inflows:
        parts.append(f'<div class="sub-group-label"><span>Inflows</span><span class="mono">{len(inflows)}</span></div>')
        for t in inflows:
            parts.append(
                f"""<div class="open-row">
                  <div class="open-row-top"><strong>{e(t['payee'])}</strong><span class="mono" style="color:var(--pos);">+{e(format_inr(int(t['amount_paise'])))}</span></div>
                  <form action="/transactions/{e(t['id'])}/save-first" method="post" style="display:flex;gap:8px;align-items:center;">
                    <input name="set_aside_add" type="text" inputmode="decimal" class="mono" placeholder="₹ set aside" style="height:34px;">
                    <button type="submit" class="btn-chip primary" style="height:34px;flex-shrink:0;">Save first</button>
                  </form>
                  <form action="/transactions/{e(t['id'])}/resolve" method="post" style="margin-top:8px;">
                    <input type="hidden" name="action" value="keep_income">
                    <button type="submit" class="btn-chip">Skip</button>
                  </form>
                </div>"""
            )

    tx_checks = dupes + self_txs
    if tx_checks:
        parts.append(f'<div class="sub-group-label"><span>Checks</span><span class="mono">{len(tx_checks)}</span></div>')
        for t in tx_checks:
            amt = format_inr(int(t["amount_paise"]))
            if t["needs_review_reason"] == "possible_duplicate":
                parts.append(
                    f"""<div class="open-row">
                      <div class="open-row-top"><span><strong>{e(t['payee'])}</strong> · <span class="mono">{e(amt)}</span></span><span class="micro">Duplicate?</span></div>
                      <div class="chip-row">
                        <form class="inline" action="/transactions/{e(t['id'])}/resolve" method="post">
                          <input type="hidden" name="action" value="keep_both">
                          <button type="submit" class="btn-chip primary">Keep both</button>
                        </form>
                        <form class="inline" action="/transactions/{e(t['id'])}/resolve" method="post">
                          <input type="hidden" name="action" value="merge_drop">
                          <button type="submit" class="btn-chip">Drop</button>
                        </form>
                      </div>
                    </div>"""
                )
            else:
                parts.append(
                    f"""<div class="open-row">
                      <div class="open-row-top"><span><strong>{e(t['payee'])}</strong> · <span class="mono">{e(amt)}</span></span><span class="micro">Own account?</span></div>
                      <div class="chip-row">
                        <form class="inline" action="/transactions/{e(t['id'])}/resolve" method="post">
                          <input type="hidden" name="action" value="mark_transfer">
                          <button type="submit" class="btn-chip primary">Transfer</button>
                        </form>
                        <form class="inline" action="/transactions/{e(t['id'])}/resolve" method="post">
                          <input type="hidden" name="action" value="mark_expense">
                          <button type="submit" class="btn-chip">Spend</button>
                        </form>
                      </div>
                    </div>"""
                )

    return f'<section class="anim d3">{"".join(parts)}</section>'


def _render_date_grouped_activity(txs: list[Any], accounts_map: dict[str, str] | None = None) -> str:
    """PhonePe / Slice / BHIM open-canvas transaction history."""
    if not txs:
        return '<div class="empty">No activity yet. Tap + below to add.</div>'
    acct_lookup = accounts_map or {}
    groups: OrderedDict[str, list[Any]] = OrderedDict()
    for t in txs:
        groups.setdefault(str(t["date_iso"]), []).append(t)

    parts: list[str] = []
    for dt_iso, rows in groups.items():
        day_spend = sum(
            int(r["amount_paise"])
            for r in rows
            if r["kind"] == "expense" and r["direction"] == "debit"
        )
        day_total_txt = f"{format_inr(day_spend)} spent" if day_spend > 0 else ""
        items_html = ""
        for t in rows:
            is_credit = t["direction"] == "credit"
            is_neutral = t["kind"] in {"transfer", "card_payment", "pocket_topup"}
            amt_str = (
                f"+{format_inr(int(t['amount_paise']))}"
                if (is_credit and not is_neutral)
                else format_inr(int(t["amount_paise"]))
            )
            amt_cls = "upi-amt muted" if is_neutral else ("upi-amt credit" if is_credit else "upi-amt")
            acct_name = acct_lookup.get(str(t["account_id"] or ""), "")
            kind_label = (
                "Self-transfer"
                if t["kind"] == "transfer"
                else "Card bill"
                if t["kind"] == "card_payment"
                else "Wallet top-up"
                if t["kind"] == "pocket_topup"
                else str(t["category"])
            )
            short_acct = acct_name.replace(" Spending", "").replace(" Pocket", "").replace(" · ", " ").strip()
            meta_txt = " · ".join(p for p in (short_acct, kind_label) if p)

            status_html = (
                '<div class="upi-status verified"><svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M20 6L9 17l-5-5"/></svg>UTR</div>'
                if t["utr"]
                else f'<div class="upi-status">{e(str(t["source"]).capitalize())}</div>'
            )
            avatar_html = upi_row_avatar(
                str(t["payee"]),
                str(t["category"]),
                kind=str(t["kind"]),
                direction=str(t["direction"]),
                account_label=acct_name,
            )
            items_html += f"""
            <div class="upi-row">
              <div class="upi-left">
                {avatar_html}
                <div class="upi-mid">
                  <div class="upi-title">{e(t['payee'])}</div>
                  <div class="upi-meta">{e(meta_txt)}</div>
                </div>
              </div>
              <div class="upi-right">
                <div class="{amt_cls}">{e(amt_str)}</div>
                {status_html}
              </div>
            </div>"""
        parts.append(
            f'<div class="upi-date-head"><span>{e(_friendly_date(dt_iso))}</span><span class="mono">{e(day_total_txt)}</span></div>'
            f'{items_html}'
        )
    return "".join(parts)


@app.get("/", response_class=HTMLResponse)
async def home(msg: str = "") -> HTMLResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        snap = get_or_lock_today_snapshot(conn, profile)
        accounted = get_money_accounted_for(conn, profile)
        accounts = conn.execute(
            "SELECT * FROM accounts WHERE profile_id = ? ORDER BY needs_classification DESC, display_name ASC",
            (profile["id"],),
        ).fetchall()
        review_txs = conn.execute(
            "SELECT * FROM transactions WHERE profile_id = ? AND needs_review_reason IS NOT NULL ORDER BY date_iso DESC, created_at DESC",
            (profile["id"],),
        ).fetchall()
        recent_txs = conn.execute(
            "SELECT * FROM transactions WHERE profile_id = ? ORDER BY date_iso DESC, created_at DESC LIMIT 16",
            (profile["id"],),
        ).fetchall()
        promise = conn.execute(
            "SELECT * FROM promises WHERE profile_id = ? AND outcome = 'active' ORDER BY created_at DESC LIMIT 1",
            (profile["id"],),
        ).fetchone()

    view = snap["view"]
    pct_remaining = (
        0
        if view.opening_allowed_paise <= 0
        else max(0, min(100, round((view.remaining_today_paise * 100) / view.opening_allowed_paise)))
    )
    val_raw_rupees = abs(view.remaining_today_paise) // 100
    val_txt = f"{format_inr(abs(view.remaining_today_paise))} over" if view.is_over else format_inr(view.remaining_today_paise)
    kicker_txt = "Over today" if view.is_over else "Safe today"
    sub_txt = f"{view.days_remaining}d left · ≈ {format_inr(view.tomorrow_preview_paise)} tmrw"
    oldest = snap["oldest_balance_age_days"]
    oldest_txt = f"Oldest check {oldest}d ago" if oldest is not None else "Unchecked"

    notice = ""
    if msg == "demo_ready":
        notice = '<div class="toast anim">Sample demo loaded.</div>'
    elif msg == "saved":
        notice = '<div class="toast anim">Saved.</div>'

    promise_row = (
        f'<a href="/review" class="strip-link">'
        f'<span style="width:8px;height:8px;border-radius:50%;background:var(--pos);flex-shrink:0;margin:0 15px;"></span>'
        f'<div class="strip-body"><div class="strip-title" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{e(promise["text"])}</div>'
        f'<div class="strip-sub">This week\'s promise</div></div>'
        f'<span class="micro">→</span></a>'
        if promise
        else ""
    )

    accounts_map = {str(a["id"]): str(a["display_name"]) for a in accounts}

    body = f"""
    {_topbar(_user_avatar_link(str(profile['user_name'])))}
    {notice}

    <section class="anim d1">
      {render_radial_gauge(
          pct_remaining=pct_remaining,
          is_over=view.is_over,
          kicker=kicker_txt,
          value_text=val_txt,
          value_raw_rupees=val_raw_rupees,
          sub_text=sub_txt,
      )}
      <div class="hero-pills">
        <span>Fixed <strong>{e(format_inr(view.opening_allowed_paise))}</strong></span>
        <span>·</span>
        <span>Spent <strong>{e(format_inr(view.spent_today_paise))}</strong></span>
      </div>
    </section>

    <section class="anim d2">
      <div class="metric-row">
        <a href="/review" class="metric-link">
          <div class="money-k">Spending pool</div>
          <div class="money-v">{e(format_inr(snap['spending_balance_paise']))}</div>
        </a>
        <a href="/capture?tab=income" class="metric-link">
          <div class="money-k">Set aside</div>
          <div class="money-v">{e(format_inr(snap['set_aside_paise']))}</div>
        </a>
      </div>

      <a href="/review" class="strip-link">
        {render_mini_ring(accounted['percent'])}
        <div class="strip-body">
          <div class="strip-title">{e(accounted['label'])}</div>
          <div class="strip-sub">{e(oldest_txt)}</div>
        </div>
        <span class="micro">→</span>
      </a>
      {promise_row}
    </section>

    {_render_grouped_reviews(accounts, review_txs)}

    <section class="anim d4">
      <div class="section-head">
        <h2 class="section-title">Transaction history</h2>
        <a class="link-subtle" href="/review">Review →</a>
      </div>
      {_render_date_grouped_activity(recent_txs, accounts_map)}
    </section>
    """
    return render_page("Lasto", body, active_tab="home", is_demo=bool(profile["is_demo"]))


@app.post("/accounts/{account_id}/classify")
async def classify_account(account_id: str, account_type: str = Form(...)) -> RedirectResponse:
    if account_type not in {"spending", "savings", "credit_card", "cash_pocket", "upi_lite_pocket"}:
        raise HTTPException(status_code=400, detail="Invalid account type")
    with get_conn() as conn:
        conn.execute(
            "UPDATE accounts SET account_type = ?, needs_classification = 0 WHERE id = ?",
            (account_type, account_id),
        )
        conn.commit()
    return RedirectResponse(url="/?msg=saved", status_code=303)


@app.post("/transactions/{tx_id}/resolve")
async def resolve_transaction(tx_id: str, action: str = Form(...)) -> RedirectResponse:
    with get_conn() as conn:
        if action == "keep_both":
            conn.execute("UPDATE transactions SET needs_review_reason = NULL WHERE id = ?", (tx_id,))
        elif action == "merge_drop":
            conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        elif action == "mark_transfer":
            conn.execute("UPDATE transactions SET kind = 'transfer', needs_review_reason = NULL WHERE id = ?", (tx_id,))
        elif action == "mark_expense":
            conn.execute("UPDATE transactions SET kind = 'expense', needs_review_reason = NULL WHERE id = ?", (tx_id,))
        elif action == "keep_income":
            conn.execute("UPDATE transactions SET kind = 'income', needs_review_reason = NULL WHERE id = ?", (tx_id,))
        conn.commit()
    return RedirectResponse(url="/?msg=saved", status_code=303)


@app.post("/transactions/{tx_id}/save-first")
async def save_first_income(tx_id: str, set_aside_add: str = Form(default="0")) -> RedirectResponse:
    add_paise = parse_inr_to_paise(set_aside_add) or 0
    with get_conn() as conn:
        tx = conn.execute("SELECT profile_id FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found")
        conn.execute(
            "UPDATE profiles SET set_aside_paise = set_aside_paise + ? WHERE id = ?",
            (add_paise, tx["profile_id"]),
        )
        conn.execute("UPDATE transactions SET kind = 'income', needs_review_reason = NULL WHERE id = ?", (tx_id,))
        conn.commit()
    return RedirectResponse(url="/?msg=saved", status_code=303)


# ---------------------------------------------------------------------------
# Add / Capture (Underlined Tabs + Custom File Picker + Zero Model Jargon)
# ---------------------------------------------------------------------------

@app.get("/capture", response_class=HTMLResponse)
async def capture_page(note: str = "", tab: str = "shot") -> HTMLResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        accounted = get_money_accounted_for(conn, profile)
        jobs = conn.execute(
            "SELECT * FROM capture_jobs WHERE profile_id = ? ORDER BY received_at DESC LIMIT 5",
            (profile["id"],),
        ).fetchall()

    valid_tabs = {"shot", "voice", "type", "csv", "income"}
    active = tab if tab in valid_tabs else "shot"

    jobs_html = "".join(
        f"""<a class="upi-row" href="/receipts/{e(j['id'])}">
          <div class="upi-mid">
            <div class="upi-title" style="font-size:13.5px;">{e(j['filename'])}</div>
            <div class="upi-meta mono">{e(j['received_at'])}</div>
          </div>
          <span class="pill {_status_class(j['parse_status'])}">{e(_status_label(j['parse_status']))}</span>
        </a>"""
        for j in jobs
    )

    notice = f'<div class="toast anim">{e(note)}</div>' if note else ""
    key_warn = "" if _sarvam_configured() else '<span class="pill warn">No key</span>'

    def _utab(key: str, label: str) -> str:
        cls = "utab active" if active == key else "utab"
        return f'<button type="button" class="{cls}" data-tab="{key}">{label}</button>'

    def _pane(key: str) -> str:
        return "pane active" if active == key else "pane"

    capture_js = """
    <script>
    (function() {
      const tabs = document.querySelectorAll('.utab');
      const panes = document.querySelectorAll('.pane');
      tabs.forEach(btn => {
        btn.addEventListener('click', () => {
          const target = btn.getAttribute('data-tab');
          tabs.forEach(b => b.classList.toggle('active', b === btn));
          panes.forEach(p => p.classList.toggle('active', p.id === 'pane-' + target));
        });
      });

      // Custom dropzone filename readout (replaces ugly native file picker button)
      document.querySelectorAll('[data-file-label]').forEach(inp => {
        inp.addEventListener('change', () => {
          const el = document.getElementById(inp.getAttribute('data-file-label'));
          if (el && inp.files && inp.files[0]) el.textContent = inp.files[0].name;
        });
      });

      // Quick-fill chips on Type tab
      document.querySelectorAll('[data-fill]').forEach(chip => {
        chip.addEventListener('click', () => {
          const inp = document.getElementById('typedQuickInput');
          if (inp) { inp.value = chip.getAttribute('data-fill'); inp.focus(); }
        });
      });

      // Live split preview on Inflow tab
      const incAmt = document.getElementById('inc_amt');
      const incAside = document.getElementById('inc_aside');
      const pvAside = document.getElementById('pvAside');
      const pvPool = document.getElementById('pvPool');
      function updateSplit() {
        const a = parseFloat((incAmt && incAmt.value || '0').replace(/,/g, '')) || 0;
        const s = parseFloat((incAside && incAside.value || '0').replace(/,/g, '')) || 0;
        if (pvAside) pvAside.textContent = '₹' + Math.max(0, Math.round(s)).toLocaleString('en-IN');
        if (pvPool) pvPool.textContent = '₹' + Math.max(0, Math.round(a - s)).toLocaleString('en-IN');
      }
      if (incAmt) incAmt.addEventListener('input', updateSplit);
      if (incAside) incAside.addEventListener('input', updateSplit);

      // Voice recorder with pulse rings
      const mic = document.getElementById('voiceBtn');
      const stage = document.getElementById('micStage');
      const status = document.getElementById('voiceStatus');
      if (!mic || !navigator.mediaDevices || !window.MediaRecorder) {
        if (status) status.textContent = 'Mic unavailable · use Type';
        return;
      }
      let recorder = null, chunks = [], recording = false;
      mic.addEventListener('click', async function() {
        if (!recording) {
          try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            recorder = new MediaRecorder(stream);
            chunks = [];
            recorder.ondataavailable = (ev) => { if (ev.data.size > 0) chunks.push(ev.data); };
            recorder.onstop = async () => {
              stream.getTracks().forEach(t => t.stop());
              status.textContent = 'Transcribing…';
              const cleanType = (recorder.mimeType || 'audio/webm').split(';')[0].trim() || 'audio/webm';
              const ext = cleanType.includes('mp4') ? 'm4a' : (cleanType.includes('ogg') ? 'ogg' : 'webm');
              const blob = new Blob(chunks, { type: cleanType });
              const fd = new FormData();
              fd.append('audio', blob, 'note.' + ext);
              try {
                const resp = await fetch('/capture/voice', { method: 'POST', body: fd });
                const data = await resp.json();
                if (!resp.ok || !data.ok) {
                  status.textContent = data.error || 'Could not log voice note';
                  return;
                }
                if (!data.inserted) {
                  status.textContent = '“' + (data.transcript || '') + '” — no amount heard, try again';
                  return;
                }
                status.innerHTML = '';
                const msgSpan = document.createElement('span');
                msgSpan.textContent = '“' + data.transcript + '” · ' + data.inserted + ' logged · ';
                const homeLink = document.createElement('a');
                homeLink.href = '/';
                homeLink.className = 'link-subtle';
                homeLink.textContent = 'View on Home →';
                status.appendChild(msgSpan);
                status.appendChild(homeLink);
              } catch (err) {
                status.textContent = 'Upload failed';
              }
            };
            recorder.start();
            recording = true;
            mic.classList.add('recording');
            if (stage) stage.classList.add('recording');
            status.textContent = 'Listening… tap to stop';
          } catch (err) {
            status.textContent = 'Microphone blocked';
          }
        } else {
          recording = false;
          mic.classList.remove('recording');
          if (stage) stage.classList.remove('recording');
          recorder.stop();
        }
      });
    })();
    </script>"""

    mic_svg = '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="22"/></svg>'
    scan_svg = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><line x1="7" y1="12" x2="17" y2="12"/></svg>'
    csv_svg = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="16" y2="17"/></svg>'

    body = f"""
    {_topbar(key_warn)}
    <div class="anim d1" style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px;">
      <h1>Add</h1>
      <span class="micro">{e(accounted['label'])}</span>
    </div>
    {notice}

    <div class="underline-tabs anim d1" role="tablist">
      {_utab("shot", "Receipt")}
      {_utab("voice", "Voice")}
      {_utab("type", "Type")}
      {_utab("csv", "Statement")}
      {_utab("income", "Inflow")}
    </div>

    <div id="pane-shot" class="{_pane('shot')}">
      <form action="/share-target" method="post" enctype="multipart/form-data">
        <label class="drop-label" for="receiptFile">
          <div class="drop-icon">{scan_svg}</div>
          <span class="drop-title" id="receiptFileName">Choose screenshot or PDF</span>
          <span class="drop-sub">Share directly from Navi, PhonePe, GPay, Paytm, or Slice</span>
        </label>
        <input id="receiptFile" class="file-hidden" type="file" name="media" data-file-label="receiptFileName" accept="image/png,image/jpeg,image/webp,image/*,application/pdf" required>
        <div class="field">
          <input type="text" name="text" placeholder="Note (optional)">
        </div>
        <button type="submit" style="margin-top:12px;">Add receipt</button>
      </form>
      {f'<div class="section-head"><h2 class="section-title">Recent scans</h2></div>{jobs_html}' if jobs_html else ''}
    </div>

    <div id="pane-voice" class="{_pane('voice')}">
      <div id="micStage" class="mic-stage">
        <span class="pulse-ring r1"></span>
        <span class="pulse-ring r2"></span>
        <span class="pulse-ring r3"></span>
        <button type="button" id="voiceBtn" class="mic-btn" aria-label="Record">{mic_svg}</button>
      </div>
      <div id="voiceStatus" class="mic-hint">Tap to speak in Hindi, Hinglish, English, or more</div>
    </div>

    <div id="pane-type" class="{_pane('type')}">
      <form action="/capture/text" method="post">
        <input id="typedQuickInput" type="text" name="text" placeholder="chai 20, auto 60, canteen 120" required>
        <div class="chip-row" style="margin-top:10px;">
          <button type="button" class="btn-chip" data-fill="chai 20, auto 60">chai 20, auto 60</button>
          <button type="button" class="btn-chip" data-fill="lunch 140">lunch 140</button>
          <button type="button" class="btn-chip" data-fill="cab 180">cab 180</button>
        </div>
        <button type="submit" style="margin-top:14px;">Add expense</button>
      </form>
    </div>

    <div id="pane-csv" class="{_pane('csv')}">
      <form action="/capture/statement" method="post" enctype="multipart/form-data">
        <label class="drop-label" for="csvFile">
          <div class="drop-icon">{csv_svg}</div>
          <span class="drop-title" id="csvFileName">Choose bank or card CSV</span>
          <span class="drop-sub">Exact UTR auto-dedupe · asks on everything else</span>
        </label>
        <input id="csvFile" class="file-hidden" type="file" name="statement" data-file-label="csvFileName" accept=".csv,text/csv" required>
        <button type="submit" style="margin-top:12px;">Import statement</button>
      </form>
    </div>

    <div id="pane-income" class="{_pane('income')}">
      <form action="/capture/income" method="post">
        <div class="grid-2">
          <div>
            <label for="inc_amt">Amount (₹)</label>
            <input id="inc_amt" name="amount" type="text" inputmode="decimal" class="mono" placeholder="12000" required>
          </div>
          <div>
            <label for="inc_aside">Set aside (₹)</label>
            <input id="inc_aside" name="set_aside_add" type="text" inputmode="decimal" class="mono" placeholder="0">
          </div>
        </div>
        <div class="split-preview">
          <div><div class="micro">Set aside</div><strong id="pvAside" class="mono" style="font-size:16px;">₹0</strong></div>
          <div><div class="micro">To spending pool</div><strong id="pvPool" class="mono" style="font-size:16px;color:var(--pos);">₹0</strong></div>
        </div>
        <div class="field">
          <label for="inc_src">Source</label>
          <input id="inc_src" name="source_label" type="text" placeholder="Allowance / Salary / Client" required>
        </div>
        <button type="submit" style="margin-top:14px;">Add confirmed inflow</button>
      </form>
    </div>

    <div class="foot-note">Extraction powered by Sarvam AI · Document AI, Saaras v4 &amp; 105B</div>
    """
    return render_page("Lasto — Add", body, active_tab="capture", is_demo=bool(profile["is_demo"]), extra_script=capture_js)


async def _run_document_ai_job(job_id: str, file_bytes: bytes, filename: str, content_type: str) -> None:
    try:
        result = await extract_payment_receipt(file_bytes, filename, content_type)
        status = "parsed" if result.get("ok") else "error"
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "stage": "exception", "error": str(exc)}
        status = "error"

    linked_tx_id: str | None = None
    tx_action: str | None = None
    with get_conn() as conn:
        job = conn.execute("SELECT * FROM capture_jobs WHERE id = ?", (job_id,)).fetchone()
        if job and status == "parsed":
            profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (job["profile_id"],)).fetchone()
            parsed = (result.get("data") or {}).get("result") or {}
            amt_paise = parse_inr_to_paise(parsed.get("amount_inr"))
            pay_status = normalize_status(parsed.get("status"))
            if profile and amt_paise and amt_paise > 0 and pay_status != "failed":
                acc_hint = parsed.get("source_account_hint")
                account_id: str | None = None
                if acc_hint:
                    key_hint = normalize_account_key(str(acc_hint))
                    type_hint = infer_account_type_hint(str(acc_hint))
                    existing_acc = conn.execute(
                        "SELECT id FROM accounts WHERE profile_id = ? AND key_hint = ?",
                        (profile["id"], key_hint),
                    ).fetchone()
                    if existing_acc:
                        account_id = str(existing_acc["id"])
                    else:
                        account_id = ensure_account(
                            conn,
                            str(profile["id"]),
                            key_hint=key_hint,
                            display_name=str(acc_hint),
                            account_type_hint=type_hint,
                            needs_classification=True,
                        )
                direction = str(parsed.get("direction") or "debit").lower()
                if direction not in {"debit", "credit"}:
                    direction = "debit"
                tx_date = parse_receipt_datetime(parsed.get("payment_date_time"), fallback_date_iso=today_iso())
                utr = extract_utr(str(parsed.get("utr_or_ref") or ""))
                tx_res = record_transaction(
                    conn,
                    profile,
                    date_iso=tx_date,
                    amount_paise=amt_paise,
                    direction=direction,
                    payee=str(parsed.get("payee_or_sender") or parsed.get("app_name") or "UPI receipt"),
                    category="Other",
                    utr=utr,
                    account_id=account_id,
                    source="screenshot",
                    raw_note=str(job["share_text"] or ""),
                    receipt_file_path=str(job["saved_path"]),
                )
                linked_tx_id = tx_res.get("tx_id")
                tx_action = str(tx_res.get("status") or "")

        conn.execute(
            "UPDATE capture_jobs SET parse_status = ?, parse_result_json = ?, linked_tx_id = ?, tx_action = ? WHERE id = ?",
            (status, json.dumps(result, ensure_ascii=False, indent=2), linked_tx_id, tx_action, job_id),
        )
        conn.commit()


@app.post("/share-target")
async def share_target(
    background_tasks: BackgroundTasks,
    media: list[UploadFile] = File(default=[]),
    title: str = Form(default=""),
    text: str = Form(default=""),
) -> RedirectResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        profile_id = str(profile["id"])

    uploaded = media[0] if media else None
    if uploaded is None:
        return RedirectResponse(url="/capture?note=No+file", status_code=303)

    content_type = (uploaded.content_type or "application/octet-stream").lower()
    if not (content_type.startswith(ALLOWED_MIME_PREFIXES) or content_type in ALLOWED_EXACT_MIMES):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {content_type}")
    file_bytes = await uploaded.read(MAX_UPLOAD_BYTES + 1)
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB limit.")

    job_id = uuid.uuid4().hex[:12]
    safe_filename = Path(uploaded.filename or "shared-receipt").name[:120]
    save_path = UPLOADS_DIR / f"{job_id}{_safe_ext(safe_filename, content_type)}"
    save_path.write_bytes(file_bytes)

    initial_status = "processing" if _sarvam_configured() else "skipped_no_key"
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO capture_jobs
            (id, profile_id, received_at, filename, content_type, size_bytes, share_title, share_text,
             saved_path, parse_status, parse_result_json, linked_tx_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                job_id,
                profile_id,
                _now_iso(),
                safe_filename,
                content_type,
                len(file_bytes),
                title[:200],
                text[:1000],
                str(save_path),
                initial_status,
            ),
        )
        conn.commit()

    if initial_status == "processing":
        background_tasks.add_task(_run_document_ai_job, job_id, file_bytes, safe_filename, content_type)
    return RedirectResponse(url=f"/receipts/{job_id}", status_code=303)


@app.post("/capture/voice")
async def capture_voice(audio: UploadFile = File(...)) -> JSONResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return JSONResponse({"ok": False, "error": "Complete setup first."}, status_code=400)
    if not _sarvam_configured():
        return JSONResponse({"ok": False, "error": "Missing API key."}, status_code=400)

    audio_bytes = await audio.read(MAX_UPLOAD_BYTES + 1)
    if len(audio_bytes) > MAX_UPLOAD_BYTES:
        return JSONResponse({"ok": False, "error": "File too large."}, status_code=413)

    parsed = await transcribe_and_extract_voice(
        audio_bytes,
        audio.filename or "note.webm",
        audio.content_type or "audio/webm",
        fallback_date_iso=today_iso(),
    )
    if not parsed.get("ok"):
        return JSONResponse(parsed, status_code=502)

    inserted = 0
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile:
            for item in parsed.get("items", []):
                record_transaction(
                    conn,
                    profile,
                    date_iso=item["date_iso"],
                    amount_paise=item["amount_paise"],
                    direction=item["direction"],
                    payee=item["payee"],
                    category=item["category"],
                    source="voice",
                    raw_note=parsed.get("transcript", ""),
                )
                inserted += 1
            conn.commit()

    return JSONResponse({"ok": True, "transcript": parsed.get("transcript", ""), "inserted": inserted})


@app.post("/capture/text")
async def capture_text(text: str = Form(...)) -> RedirectResponse:
    raw = text.strip()
    if not raw:
        return RedirectResponse(url="/capture?tab=type&note=Enter+a+note", status_code=303)
    items = (
        await parse_text_entries_with_105b(raw, fallback_date_iso=today_iso())
        if _sarvam_configured()
        else []
    )
    if not items:
        return RedirectResponse(url="/capture?tab=type&note=No+amount+found", status_code=303)
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        for item in items:
            record_transaction(
                conn,
                profile,
                date_iso=item["date_iso"],
                amount_paise=item["amount_paise"],
                direction=item["direction"],
                payee=item["payee"],
                category=item["category"],
                source="typed",
                raw_note=raw,
            )
        conn.commit()
    return RedirectResponse(url="/?msg=saved", status_code=303)


@app.post("/capture/statement")
async def capture_statement(statement: UploadFile = File(...)) -> RedirectResponse:
    raw = await statement.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Statement exceeds 10 MB limit.")
    rows = parse_csv_statement(raw, fallback_date_iso=today_iso())
    inserted = 0
    merged = 0
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        for r in rows:
            res = record_transaction(
                conn,
                profile,
                date_iso=r["date_iso"],
                amount_paise=r["amount_paise"],
                direction=r["direction"],
                payee=r["payee"],
                utr=r["utr"],
                source="statement",
                raw_note=r["raw_note"],
            )
            if res["status"] == "merged":
                merged += 1
            else:
                inserted += 1
        conn.execute(
            "UPDATE profiles SET last_balance_checked_at = ? WHERE id = ?",
            (today_iso(), profile["id"]),
        )
        conn.commit()
    return RedirectResponse(
        url=f"/capture?tab=csv&note=Imported+{inserted}+new,+merged+{merged}+exact+UTR+matches",
        status_code=303,
    )


@app.post("/capture/income")
async def capture_income(
    amount: str = Form(...),
    set_aside_add: str = Form(default="0"),
    source_label: str = Form(...),
) -> RedirectResponse:
    amt_paise = parse_inr_to_paise(amount)
    if not amt_paise or amt_paise <= 0:
        return RedirectResponse(url="/capture?tab=income&note=Invalid+amount", status_code=303)
    aside_paise = parse_inr_to_paise(set_aside_add) or 0
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        acc = conn.execute(
            "SELECT id FROM accounts WHERE profile_id = ? AND account_type = 'spending' AND needs_classification = 0 ORDER BY id ASC LIMIT 1",
            (profile["id"],),
        ).fetchone()
        if acc is None:
            acc = conn.execute(
                "SELECT id FROM accounts WHERE profile_id = ? AND account_type = 'spending' ORDER BY id ASC LIMIT 1",
                (profile["id"],),
            ).fetchone()
        acc_id = str(acc["id"]) if acc else None
        if acc_id:
            conn.execute(
                "UPDATE accounts SET balance_paise = balance_paise + ? WHERE id = ?",
                (amt_paise, acc_id),
            )
        conn.execute(
            "UPDATE profiles SET set_aside_paise = set_aside_paise + ? WHERE id = ?",
            (aside_paise, profile["id"]),
        )
        record_transaction(
            conn,
            profile,
            date_iso=today_iso(),
            amount_paise=amt_paise,
            direction="credit",
            payee=source_label.strip() or "Income",
            category="Income",
            account_id=acc_id,
            source="typed",
            explicit_kind="income",
        )
        conn.commit()
    return RedirectResponse(url="/?msg=saved", status_code=303)


@app.get("/receipts/{job_id}", response_class=HTMLResponse)
async def view_receipt(job_id: str) -> HTMLResponse:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM capture_jobs WHERE id = ?", (job_id,)).fetchone()
        profile = get_active_profile(conn)
    if row is None:
        raise HTTPException(status_code=404, detail="Receipt not found")

    status = row["parse_status"]
    auto_refresh = 2 if status == "processing" else None
    raw_json = row["parse_result_json"]

    tl_cls2 = "done" if status == "parsed" else ("active" if status == "processing" else "")
    tl_cls3 = "done" if status == "parsed" else ""
    tx_action = str(row["tx_action"] or "")
    step3_label = "Merged" if tx_action == "merged" else "Logged"
    outcome_label = "Merged · UTR match" if tx_action == "merged" else "Added"

    timeline_html = f"""
    <div class="timeline anim d1">
      <div class="tl-step done"><span class="tl-dot"></span>Uploaded</div>
      <div class="tl-line"></div>
      <div class="tl-step {tl_cls2}"><span class="tl-dot"></span>Extracted</div>
      <div class="tl-line"></div>
      <div class="tl-step {tl_cls3}"><span class="tl-dot"></span>{e(step3_label)}</div>
    </div>"""

    retry_html = (
        f'<form action="/receipts/{e(job_id)}/retry" method="post" style="margin-top:12px;">'
        '<button type="submit" class="btn-secondary">Retry scan</button></form>'
        if row["saved_path"] and status in {"error", "skipped_no_key"} and _sarvam_configured()
        else ""
    )

    if not raw_json:
        detail_html = (
            '<div class="sub anim d2">Reading receipt…</div>'
            if status == "processing"
            else f'<div class="sub anim d2">Missing API key.</div>{retry_html}'
        )
    else:
        outer = json.loads(raw_json)
        if not outer.get("ok"):
            detail_html = f'<div class="anim d2"><pre>{e(raw_json)}</pre>{retry_html}</div>'
        else:
            parsed = (outer.get("data") or {}).get("result") or {}
            elapsed = outer.get("elapsed_sec", "—")
            rows_html = "".join(
                f'<div class="kv-row"><span class="kv-k">{e(label)}</span><span class="kv-v mono">{e(parsed.get(key) or "—")}</span></div>'
                for label, key in [
                    ("Direction", "direction"),
                    ("UTR", "utr_or_ref"),
                    ("Date", "payment_date_time"),
                    ("Account", "source_account_hint"),
                    ("App", "app_name"),
                    ("Status", "status"),
                ]
            )
            detail_html = f"""
            <div class="anim d2">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <span class="micro" style="color:var(--pos);text-transform:uppercase;letter-spacing:0.08em;font-weight:700;">{e(outcome_label)}</span>
                <span class="micro mono">{e(elapsed)}s</span>
              </div>
              <div class="mono" style="font-size:40px;font-weight:600;letter-spacing:-0.04em;margin:4px 0 2px;">{e('₹' + str(parsed['amount_inr']) if parsed.get('amount_inr') else '—')}</div>
              <div class="sub" style="margin-bottom:14px;">{e(parsed.get('payee_or_sender') or 'Unknown')}</div>
              <div style="border-top:1px solid var(--line);">{rows_html}</div>
              <details>
                <summary>Raw JSON</summary>
                <pre>{e(raw_json)}</pre>
              </details>
            </div>"""

    body = f"""
    {_topbar(f'<span class="pill {_status_class(status)}">{e(_status_label(status))}</span>')}
    <p style="margin:0 0 6px;"><a class="ghost-link" href="/">← Home</a></p>
    {timeline_html}
    {detail_html}
    """
    return render_page(
        f"Lasto — Scan {job_id}",
        body,
        active_tab="capture",
        is_demo=bool(profile["is_demo"]) if profile else False,
        auto_refresh_sec=auto_refresh,
    )


@app.post("/receipts/{job_id}/retry")
async def retry_receipt(job_id: str, background_tasks: BackgroundTasks) -> RedirectResponse:
    if not _sarvam_configured():
        raise HTTPException(status_code=400, detail="SARVAM_API_KEY is not configured.")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT filename, content_type, saved_path FROM capture_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        if row is None or not row["saved_path"]:
            raise HTTPException(status_code=404, detail="Receipt file not found.")
        file_path = Path(row["saved_path"])
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Saved file missing on disk.")
        conn.execute(
            "UPDATE capture_jobs SET parse_status = 'processing', parse_result_json = NULL, tx_action = NULL WHERE id = ?",
            (job_id,),
        )
        conn.commit()
    background_tasks.add_task(
        _run_document_ai_job,
        job_id,
        file_path.read_bytes(),
        str(row["filename"]),
        str(row["content_type"]),
    )
    return RedirectResponse(url=f"/receipts/{job_id}", status_code=303)


# ---------------------------------------------------------------------------
# Buy? (Open-Canvas Live Arithmetic Calculator — Zero AI)
# ---------------------------------------------------------------------------

@app.get("/buy", response_class=HTMLResponse)
async def buy_page(amount: str = "", item: str = "") -> HTMLResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        snap = get_or_lock_today_snapshot(conn, profile)

    days_now = max(1, snap["days_remaining"])
    cycle_days = max(1, int(profile["cycle_days"] or 30))

    purchase_paise = parse_inr_to_paise(amount) if amount else None
    if purchase_paise and purchase_paise > 0:
        calc = format_before_you_buy(
            purchase_paise=purchase_paise,
            days_until_next_inflow=days_now,
            cycle_days=cycle_days,
        )
        now_p = int(calc["per_day_now_paise"])
        after_p = int(calc["per_day_after_paise"])
        max_p = max(now_p, after_p, 1)
        now_w = round((now_p * 100) / max_p)
        after_w = round((after_p * 100) / max_p)
        sentence = str(calc["sentence"])
        now_lbl = f"{format_inr(now_p)}/d"
        after_lbl = f"{format_inr(after_p)}/d"
        hidden_style = ""
    else:
        sentence, now_lbl, after_lbl, now_w, after_w = "", "—", "—", 0, 0
        hidden_style = "display:none;"

    buy_js = f"""
    <script>
    (function() {{
      const daysNow = {days_now};
      const cycleDays = {cycle_days};
      const inp = document.getElementById('buyAmt');
      const box = document.getElementById('buyLive');
      const sent = document.getElementById('buySentence');
      const nv = document.getElementById('buyNowVal');
      const av = document.getElementById('buyAfterVal');
      const nb = document.getElementById('buyNowBar');
      const ab = document.getElementById('buyAfterBar');
      function fmt(r) {{ return '₹' + r.toLocaleString('en-IN'); }}
      function renderLive() {{
        const raw = (inp.value || '').replace(/,/g, '').trim();
        const num = parseFloat(raw);
        if (!num || num <= 0) {{ box.style.display = 'none'; return; }}
        const paise = Math.round(num * 100);
        const nowR = Math.floor((paise + Math.floor((daysNow * 100) / 2)) / (daysNow * 100));
        const aftR = Math.floor((paise + Math.floor((cycleDays * 100) / 2)) / (cycleDays * 100));
        const maxR = Math.max(nowR, aftR, 1);
        const dWord = daysNow === 1 ? 'day' : 'days';
        sent.textContent = fmt(Math.round(num)) + ' now costs ' + fmt(nowR) + ' a day for ' + daysNow + ' ' + dWord + '; after payday, about ' + fmt(aftR) + ' a day over ' + cycleDays + '.';
        nv.textContent = fmt(nowR) + '/d';
        av.textContent = fmt(aftR) + '/d';
        nb.style.width = Math.round((nowR * 100) / maxR) + '%';
        ab.style.width = Math.round((aftR * 100) / maxR) + '%';
        box.style.display = 'block';
      }}
      inp.addEventListener('input', renderLive);
      document.querySelectorAll('[data-preset]').forEach(c => {{
        c.addEventListener('click', () => {{
          inp.value = c.getAttribute('data-preset');
          renderLive();
        }});
      }});
    }})();
    </script>"""

    body = f"""
    {_topbar(_user_avatar_link(str(profile['user_name'])))}
    <div class="anim d1" style="display:flex;justify-content:space-between;align-items:baseline;">
      <h1>Buy?</h1>
      <span class="micro mono">{e(format_inr(snap['view'].opening_allowed_paise))}/d fixed</span>
    </div>

    <form class="anim d1" action="/buy" method="get">
      <div class="big-input-wrap">
        <span class="big-rupee">₹</span>
        <input id="buyAmt" class="big-input" name="amount" type="text" inputmode="decimal" value="{e(amount)}" placeholder="2000" aria-label="Amount" required>
      </div>
      <div class="chip-row" style="justify-content:center;margin-bottom:14px;">
        <button type="button" class="btn-chip" data-preset="500">₹500</button>
        <button type="button" class="btn-chip" data-preset="1500">₹1,500</button>
        <button type="button" class="btn-chip" data-preset="2000">₹2,000</button>
        <button type="button" class="btn-chip" data-preset="5000">₹5,000</button>
      </div>
      <input name="item" type="text" value="{e(item)}" placeholder="Item (optional)">
      <button type="submit" style="margin-top:10px;">Compare</button>
    </form>

    <div id="buyLive" class="cmp-block anim d2" style="{hidden_style}">
      <div id="buySentence" style="font-size:15.5px;font-weight:500;line-height:1.45;margin-bottom:14px;">{e(sentence)}</div>
      <div class="cmp-row">
        <div class="cmp-top"><span class="sub">Now · {days_now}d</span><strong class="mono" id="buyNowVal">{e(now_lbl)}</strong></div>
        <div class="cmp-track"><div class="cmp-bar" id="buyNowBar" style="width:{now_w}%"></div></div>
      </div>
      <div class="cmp-row">
        <div class="cmp-top"><span class="sub">After inflow · {cycle_days}d</span><strong class="mono" id="buyAfterVal">{e(after_lbl)}</strong></div>
        <div class="cmp-track"><div class="cmp-bar soft" id="buyAfterBar" style="width:{after_w}%"></div></div>
      </div>
      <div class="micro" style="margin-top:12px;">Pure arithmetic · zero AI</div>
    </div>
    """
    return render_page("Lasto — Buy?", body, active_tab="buy", is_demo=bool(profile["is_demo"]), extra_script=buy_js)


# ---------------------------------------------------------------------------
# Weekly Review (Underlined Tabs: Balances | Promise | Worth it?)
# ---------------------------------------------------------------------------

def _friendly_age(iso: str | None) -> str:
    if not iso:
        return "Never checked"
    try:
        days = max(0, (date.today() - date.fromisoformat(str(iso)[:10])).days)
    except ValueError:
        return str(iso)
    if days == 0:
        return "Today"
    if days == 1:
        return "1d ago"
    return f"{days}d ago"


def _paise_to_input(paise: int) -> str:
    rupees, rem = divmod(abs(paise), 100)
    return f"{rupees}.{rem:02d}" if rem else str(rupees)


@app.get("/review", response_class=HTMLResponse)
async def review_page(msg: str = "", tab: str = "balances") -> HTMLResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        snap = get_or_lock_today_snapshot(conn, profile)
        accounted = get_money_accounted_for(conn, profile)
        accounts_all = conn.execute("SELECT * FROM accounts WHERE profile_id = ?", (profile["id"],)).fetchall()
        spending_accounts = conn.execute(
            "SELECT * FROM accounts WHERE profile_id = ? AND account_type IN ('spending','cash_pocket','upi_lite_pocket') ORDER BY display_name",
            (profile["id"],),
        ).fetchall()
        expenses = conn.execute(
            "SELECT * FROM transactions WHERE profile_id = ? AND kind = 'expense' AND direction = 'debit' ORDER BY (worth_it IS NOT NULL) ASC, date_iso DESC, created_at DESC LIMIT 16",
            (profile["id"],),
        ).fetchall()
        active_promise = conn.execute(
            "SELECT * FROM promises WHERE profile_id = ? AND outcome = 'active' ORDER BY created_at DESC LIMIT 1",
            (profile["id"],),
        ).fetchone()
        past_promises = conn.execute(
            "SELECT * FROM promises WHERE profile_id = ? AND outcome != 'active' ORDER BY created_at DESC LIMIT 6",
            (profile["id"],),
        ).fetchall()

    valid_tabs = {"balances", "promise", "worth"}
    active = tab if tab in valid_tabs else "balances"
    unrated = [t for t in expenses if t["worth_it"] is None]
    rated = [t for t in expenses if t["worth_it"] is not None]

    accounts_map = {str(a["id"]): str(a["display_name"]) for a in accounts_all}
    notice = f'<div class="toast anim">{e(msg)}</div>' if msg else ""
    oldest = snap["oldest_balance_age_days"]
    oldest_txt = f"oldest {oldest}d ago" if oldest is not None else "no check yet"

    if accounted["status"] == "pending":
        acct_title = "Pending check"
        acct_sub = oldest_txt
    else:
        gap = int(accounted["gap_paise"] or 0)
        gap_txt = "Exact match" if gap == 0 else f"{format_inr(abs(gap))} unlogged"
        acct_title = f"{accounted['percent']}% accounted"
        acct_sub = f"{gap_txt} · {oldest_txt}"

    def _utab(key: str, label: str) -> str:
        cls = "utab active" if active == key else "utab"
        return f'<button type="button" class="{cls}" data-tab="{key}">{label}</button>'

    def _pane(key: str) -> str:
        return "pane active" if active == key else "pane"

    rail_labels = {
        "spending": "Bank",
        "upi_lite_pocket": "UPI Lite",
        "cash_pocket": "Cash",
    }
    acc_rows = "".join(
        f"""<div class="bal-row">
          <div style="min-width:0;">
            <div style="font-size:14px;font-weight:550;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{e(a['display_name'])}</div>
            <div class="micro">{e(rail_labels.get(str(a['account_type']), 'Account'))} · {e(_friendly_age(a['balance_checked_at']))}</div>
          </div>
          <div class="bal-input-wrap">
            <span class="bal-prefix">₹</span>
            <input class="bal-input bal-live" name="bal_{e(a['id'])}" type="text" inputmode="decimal" value="{e(_paise_to_input(int(a['balance_paise'])))}" aria-label="{e(a['display_name'])} balance">
          </div>
        </div>"""
        for a in spending_accounts
    )

    check_svg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>'
    cross_svg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'

    def _worth_row(t: Any) -> str:
        w = t["worth_it"]
        yes_cls = "rate-btn yes-on" if w == "yes" else "rate-btn"
        no_cls = "rate-btn no-on" if w == "no" else "rate-btn"
        acct_name = accounts_map.get(str(t["account_id"] or ""), "")
        avatar = upi_row_avatar(str(t["payee"]), str(t["category"]), kind=str(t["kind"]), direction=str(t["direction"]), account_label=acct_name)
        return f"""
        <div class="upi-row">
          <div class="upi-left">
            {avatar}
            <div class="upi-mid">
              <div class="upi-title">{e(t['payee'])}</div>
              <div class="upi-meta mono">{e(format_inr(int(t['amount_paise'])))} · {e(_friendly_date(str(t['date_iso'])))}</div>
            </div>
          </div>
          <div style="display:flex;gap:6px;flex-shrink:0;">
            <form class="inline" action="/transactions/{e(t['id'])}/worth" method="post">
              <input type="hidden" name="worth_it" value="yes">
              <button type="submit" class="{yes_cls}" aria-label="Worth it" title="Worth it">{check_svg}</button>
            </form>
            <form class="inline" action="/transactions/{e(t['id'])}/worth" method="post">
              <input type="hidden" name="worth_it" value="no">
              <button type="submit" class="{no_cls}" aria-label="Not worth it" title="Not worth it">{cross_svg}</button>
            </form>
          </div>
        </div>"""

    worth_parts: list[str] = []
    if unrated:
        worth_parts.append(f'<div class="sub-group-label" style="padding-top:2px;"><span>To rate</span><span class="mono">{len(unrated)}</span></div>')
        worth_parts.extend(_worth_row(t) for t in unrated)
    if rated:
        worth_parts.append(f'<div class="sub-group-label"><span>Rated</span><span class="mono">{len(rated)}</span></div>')
        worth_parts.extend(_worth_row(t) for t in rated)
    worth_html = "".join(worth_parts) or '<div class="empty">No expenses to review yet.</div>'

    if active_promise:
        promise_block = f"""
        <div style="padding:8px 0 6px;">
          <div class="micro" style="text-transform:uppercase;letter-spacing:0.08em;">This week</div>
          <div style="font-size:18px;font-weight:650;letter-spacing:-0.02em;margin:6px 0 2px;line-height:1.3;">{e(active_promise['text'])}</div>
          <div class="outcome-bar">
            <form action="/promises/{e(active_promise['id'])}/outcome" method="post">
              <input type="hidden" name="outcome" value="kept">
              <button type="submit" class="outcome-btn kept">Kept</button>
            </form>
            <form action="/promises/{e(active_promise['id'])}/outcome" method="post">
              <input type="hidden" name="outcome" value="partial">
              <button type="submit" class="outcome-btn partial">Partial</button>
            </form>
            <form action="/promises/{e(active_promise['id'])}/outcome" method="post">
              <input type="hidden" name="outcome" value="missed">
              <button type="submit" class="outcome-btn">Missed</button>
            </form>
          </div>
        </div>"""
    else:
        promise_block = """
        <form action="/promises" method="post" style="padding:6px 0 10px;">
          <label for="promise_text">Next week's promise</label>
          <input id="promise_text" name="text" type="text" placeholder="e.g. Skip orders after 10 PM" required>
          <button type="submit" style="margin-top:10px;">Set promise</button>
        </form>"""

    past_html = ""
    if past_promises:
        rows = "".join(
            f'<div class="hist-row"><div class="hist-left"><span class="hist-dot {e(p["outcome"])}"></span>'
            f'<span class="hist-txt">{e(p["text"])}</span></div>'
            f'<span class="micro" style="flex-shrink:0;">{e(str(p["outcome"]).capitalize())}</span></div>'
            for p in past_promises
        )
        past_html = f'<div class="section-head"><h2 class="section-title">History</h2></div>{rows}'

    worth_tab_label = f"Worth it? · {len(unrated)}" if unrated else "Worth it?"
    review_js = """
    <script>
    (function() {
      const tabs = document.querySelectorAll('.utab');
      const panes = document.querySelectorAll('.pane');
      tabs.forEach(btn => {
        btn.addEventListener('click', () => {
          const target = btn.getAttribute('data-tab');
          tabs.forEach(b => b.classList.toggle('active', b === btn));
          panes.forEach(p => p.classList.toggle('active', p.id === 'pane-' + target));
        });
      });
      const inputs = document.querySelectorAll('.bal-live');
      const sumEl = document.getElementById('poolSumVal');
      function updateSum() {
        let total = 0;
        inputs.forEach(i => {
          const n = parseFloat((i.value || '0').replace(/,/g, ''));
          if (!isNaN(n) && n > 0) total += Math.round(n * 100);
        });
        const r = Math.floor(total / 100), rem = total % 100;
        if (sumEl) sumEl.textContent = '₹' + r.toLocaleString('en-IN') + (rem ? '.' + String(rem).padStart(2, '0') : '');
      }
      inputs.forEach(i => i.addEventListener('input', updateSum));
    })();
    </script>"""

    body = f"""
    {_topbar(_user_avatar_link(str(profile['user_name'])))}
    <h1 class="anim d1" style="margin-bottom:8px;">Review</h1>
    {notice}

    <div class="strip-link anim d1" style="padding:10px 0 14px;border-bottom:none;">
      {render_mini_ring(accounted['percent'], size=40)}
      <div class="strip-body">
        <div class="strip-title mono">{e(acct_title)}</div>
        <div class="strip-sub">{e(acct_sub)}</div>
      </div>
    </div>

    <div class="underline-tabs anim d1" role="tablist">
      {_utab("balances", "Balances")}
      {_utab("promise", "Promise")}
      {_utab("worth", worth_tab_label)}
    </div>

    <div id="pane-balances" class="{_pane('balances')}">
      <form action="/review/balances" method="post">
        {acc_rows}
        <div class="pool-sum">
          <span>Pooled total</span>
          <strong id="poolSumVal">{e(format_inr(snap['spending_balance_paise']))}</strong>
        </div>
        <button type="submit" style="margin-top:10px;">Save balances</button>
      </form>
      <div style="text-align:center;margin-top:14px;">
        <a class="link-subtle" href="/capture?tab=csv">Or import CSV statement →</a>
      </div>
    </div>

    <div id="pane-promise" class="{_pane('promise')}">
      {promise_block}
      {past_html}
    </div>

    <div id="pane-worth" class="{_pane('worth')}">
      {worth_html}
    </div>
    """
    return render_page("Lasto — Review", body, active_tab="review", is_demo=bool(profile["is_demo"]), extra_script=review_js)


@app.post("/review/balances")
async def save_review_balances(request: Request) -> RedirectResponse:
    form = await request.form()
    today = today_iso()
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        total = 0
        for key, val in form.items():
            if not key.startswith("bal_"):
                continue
            acc_id = key[4:]
            paise = parse_inr_to_paise(str(val))
            if paise is None:
                continue
            total += paise
            conn.execute(
                "UPDATE accounts SET balance_paise = ?, balance_checked_at = ? WHERE id = ? AND profile_id = ?",
                (paise, today, acc_id, profile["id"]),
            )
        baseline = profile["opening_baseline_balance_paise"]
        if baseline is None:
            conn.execute(
                "UPDATE profiles SET opening_baseline_balance_paise = ?, last_balance_checked_at = ? WHERE id = ?",
                (total, today, profile["id"]),
            )
        else:
            conn.execute(
                "UPDATE profiles SET last_balance_checked_at = ? WHERE id = ?",
                (today, profile["id"]),
            )
        conn.commit()
    return RedirectResponse(url="/review?tab=balances&msg=Balances+updated", status_code=303)


@app.post("/transactions/{tx_id}/worth")
async def tag_worth_it(tx_id: str, worth_it: str = Form(...)) -> RedirectResponse:
    if worth_it not in {"yes", "no"}:
        raise HTTPException(status_code=400, detail="Invalid value")
    with get_conn() as conn:
        conn.execute("UPDATE transactions SET worth_it = ? WHERE id = ?", (worth_it, tx_id))
        conn.commit()
    return RedirectResponse(url="/review?tab=worth", status_code=303)


@app.post("/promises")
async def create_promise(text: str = Form(...)) -> RedirectResponse:
    with get_conn() as conn:
        profile = get_active_profile(conn)
        if profile is None:
            return RedirectResponse(url="/onboarding", status_code=303)
        conn.execute(
            """
            INSERT INTO promises(id, profile_id, week_start_iso, text, outcome, created_at)
            VALUES (?, ?, ?, ?, 'active', ?)
            """,
            ("p-" + uuid.uuid4().hex[:8], profile["id"], get_week_start_iso(), text.strip()[:160], _now_iso()),
        )
        conn.commit()
    return RedirectResponse(url="/review?tab=promise&msg=Promise+saved", status_code=303)


@app.post("/promises/{promise_id}/outcome")
async def update_promise_outcome(promise_id: str, outcome: str = Form(...)) -> RedirectResponse:
    if outcome not in {"kept", "partial", "missed"}:
        raise HTTPException(status_code=400, detail="Invalid outcome")
    with get_conn() as conn:
        conn.execute("UPDATE promises SET outcome = ? WHERE id = ?", (outcome, promise_id))
        conn.commit()
    return RedirectResponse(url="/review?tab=promise&msg=Promise+updated", status_code=303)
