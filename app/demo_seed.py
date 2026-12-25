"""Clearly labelled Demo Mode seed so judges can explore Lasto in one tap."""

from __future__ import annotations

from datetime import date, timedelta
import sqlite3
import uuid

from app.db import _now_iso, set_active_profile_id, get_week_start_iso
from app.domain.daily_budget import compute_opening_allowed_paise, compute_spendable_pool_paise


def create_demo_profile(conn: sqlite3.Connection) -> str:
    """Create a fresh, clearly labelled demo profile with realistic Indian student/young-pro data."""
    # Remove any previous demo profile so re-entering Demo Mode stays clean
    conn.execute("DELETE FROM profiles WHERE is_demo = 1")

    today = date.today()
    next_inflow = (today + timedelta(days=11)).isoformat()
    profile_id = "demo-" + uuid.uuid4().hex[:8]

    # Pooled spending = ₹7,000 (Main Bank) + ₹2,000 (UPI Lite pocket) = ₹9,000
    # Savings kept separate = ₹15,000 (excluded from daily number)
    # Set aside = ₹3,500 (user-chosen)
    # Spendable pool start-of-day = ₹9,000 - ₹3,500 = ₹5,500 over 11 days => ₹500/day!
    conn.execute(
        """
        INSERT INTO profiles
        (id, is_demo, user_name, income_pattern, main_problem, resolution_text,
         resolution_goal_summary, next_inflow_date, cycle_days, set_aside_paise,
         opening_baseline_balance_paise, last_balance_checked_at, created_at)
        VALUES (?, 1, ?, ?, ?, ?, ?, ?, 30, ?, ?, ?, ?)
        """,
        (
            profile_id,
            "Riya Sharma",
            "lump_sum",
            "Small daily spends add up before the month ends.",
            "Keep my spending steady so I end 2027 with a 2-month cushion.",
            "Steady daily pacing toward a 2-month cushion",
            next_inflow,
            350000,   # ₹3,500 user-chosen Set aside
            1060000,  # opening balance baseline for demo "Money accounted for"
            (today - timedelta(days=2)).isoformat(),
            _now_iso(),
        ),
    )

    acc_sbi = f"{profile_id}-sbi"
    acc_hdfc_sav = f"{profile_id}-sav"
    acc_cc = f"{profile_id}-cc"
    acc_lite = f"{profile_id}-lite"
    acc_new = f"{profile_id}-new"

    accounts = [
        (acc_sbi, "sbi-1969", "SBI Spending · 1969", "spending", 700000, (today - timedelta(days=2)).isoformat(), 0),
        (acc_lite, "upi_lite", "UPI Lite Pocket", "upi_lite_pocket", 200000, (today - timedelta(days=1)).isoformat(), 0),
        (acc_hdfc_sav, "hdfc-4821", "HDFC Savings · 4821", "savings", 1500000, (today - timedelta(days=2)).isoformat(), 0),
        (acc_cc, "slice-cc-3171", "Slice Card · 3171", "credit_card", 0, None, 0),
        (acc_new, "icici-7734", "ICICI · 7734", "spending", 0, None, 1),  # Needs classification prompt!
    ]
    for row in accounts:
        conn.execute(
            """
            INSERT INTO accounts(id, profile_id, key_hint, display_name, account_type, balance_paise, balance_checked_at, needs_classification)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (row[0], profile_id, row[1], row[2], row[3], row[4], row[5], row[6]),
        )

    # Morning snapshot locked at ₹500/day for 11 days
    pool_start = compute_spendable_pool_paise(
        spending_accounts_balance_paise=900000,
        set_aside_paise=350000,
        unbilled_credit_card_paise=0,
    )
    opening = compute_opening_allowed_paise(pool_start, 11)
    conn.execute(
        """
        INSERT INTO daily_snapshots(profile_id, date_iso, opening_allowed_paise, pool_start_paise, days_remaining)
        VALUES (?, ?, ?, ?, ?)
        """,
        (profile_id, today.isoformat(), opening, pool_start, 11),
    )

    # Realistic sample transactions (clearly marked source='demo')
    d = lambda offset: (today - timedelta(days=offset)).isoformat()  # noqa: E731
    txs = [
        ("Auto to metro", 6000, "debit", "expense", "Transport", None, acc_lite, d(0), None, None),
        ("Chai stall", 2000, "debit", "expense", "Food", None, acc_lite, d(0), None, None),
        ("Chai stall", 2000, "debit", "expense", "Food", None, acc_lite, d(0), "possible_duplicate", None),
        ("Canteen lunch", 14000, "debit", "expense", "Food", "635882243575", acc_sbi, d(0), None, None),
        ("Swiggy late order", 31800, "debit", "expense", "Food", "634877403500", acc_sbi, d(1), None, "no"),
        ("College bookstore", 45000, "debit", "expense", "Study", "311086732042", acc_sbi, d(2), None, "yes"),
        ("Own savings transfer", 150000, "debit", "transfer", "Transfer", "385632276891", acc_sbi, d(3), None, None),
        ("RIYA SHARMA", 50000, "debit", "expense", "Other", None, acc_sbi, d(3), "possible_self_transfer", None),
        ("UPI Lite top-up", 50000, "debit", "pocket_topup", "Transfer", "392427990491", acc_sbi, d(4), None, None),
    ]
    tx_ids: list[str] = []
    for payee, amt, direction, kind, cat, utr, acc_id, dt, review_reason, worth_it in txs:
        tx_id = "dtx-" + uuid.uuid4().hex[:8]
        tx_ids.append(tx_id)
        ref = tx_ids[1] if review_reason == "possible_duplicate" else None
        conn.execute(
            """
            INSERT INTO transactions
            (id, profile_id, date_iso, amount_paise, direction, kind, payee, category, utr,
             account_id, source, worth_it, needs_review_reason, review_ref_id, raw_note, receipt_file_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo', ?, ?, ?, 'Sample demo item', NULL, ?)
            """,
            (tx_id, profile_id, dt, amt, direction, kind, payee, cat, utr, acc_id, worth_it, review_reason, ref, _now_iso()),
        )

    # Active weekly promise
    conn.execute(
        """
        INSERT INTO promises(id, profile_id, week_start_iso, text, outcome, created_at)
        VALUES (?, ?, ?, ?, 'active', ?)
        """,
        ("dp-" + uuid.uuid4().hex[:8], profile_id, get_week_start_iso(today), "Skip late-night food orders after 10 PM", _now_iso()),
    )

    set_active_profile_id(conn, profile_id)
    conn.commit()
    return profile_id
