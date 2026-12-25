"""SQLite persistence for Lasto (data/lasto.db, WAL mode, parameterized queries only)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from app.domain.daily_budget import (
    SPENDING_ACCOUNT_TYPES,
    compute_daily_budget_view,
    compute_opening_allowed_paise,
    compute_spendable_pool_paise,
)
from app.domain.rules import (
    TxCandidate,
    check_duplicate,
    compute_money_accounted_for,
    find_matching_self_transfer,
    is_card_bill_payment,
    is_upi_lite_topup,
    name_matches_user,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "lasto.db"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def today_iso() -> str:
    return date.today().isoformat()


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: Path | None = None) -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                is_demo INTEGER NOT NULL DEFAULT 0,
                user_name TEXT NOT NULL DEFAULT '',
                income_pattern TEXT NOT NULL,
                main_problem TEXT NOT NULL,
                resolution_text TEXT NOT NULL,
                resolution_goal_summary TEXT NOT NULL DEFAULT '',
                next_inflow_date TEXT NOT NULL,
                cycle_days INTEGER NOT NULL DEFAULT 30,
                set_aside_paise INTEGER NOT NULL DEFAULT 0,
                opening_baseline_balance_paise INTEGER,
                last_balance_checked_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                key_hint TEXT,
                display_name TEXT NOT NULL,
                account_type TEXT NOT NULL,
                balance_paise INTEGER NOT NULL DEFAULT 0,
                balance_checked_at TEXT,
                needs_classification INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                date_iso TEXT NOT NULL,
                amount_paise INTEGER NOT NULL,
                direction TEXT NOT NULL,
                kind TEXT NOT NULL,
                payee TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Other',
                utr TEXT,
                account_id TEXT,
                source TEXT NOT NULL,
                worth_it TEXT,
                needs_review_reason TEXT,
                review_ref_id TEXT,
                raw_note TEXT NOT NULL DEFAULT '',
                receipt_file_path TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS daily_snapshots (
                profile_id TEXT NOT NULL,
                date_iso TEXT NOT NULL,
                opening_allowed_paise INTEGER NOT NULL,
                pool_start_paise INTEGER NOT NULL,
                days_remaining INTEGER NOT NULL,
                PRIMARY KEY (profile_id, date_iso),
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS promises (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                week_start_iso TEXT NOT NULL,
                text TEXT NOT NULL,
                outcome TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS capture_jobs (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                share_title TEXT NOT NULL DEFAULT '',
                share_text TEXT NOT NULL DEFAULT '',
                saved_path TEXT NOT NULL,
                parse_status TEXT NOT NULL,
                parse_result_json TEXT,
                linked_tx_id TEXT,
                tx_action TEXT,
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_tx_profile_date ON transactions(profile_id, date_iso DESC);
            CREATE INDEX IF NOT EXISTS idx_tx_utr ON transactions(profile_id, utr);
            """
        )
        # Non-destructive upgrade for existing local DBs created before tx_action existed
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(capture_jobs)").fetchall()}
        if "tx_action" not in cols:
            conn.execute("ALTER TABLE capture_jobs ADD COLUMN tx_action TEXT")
        conn.commit()


def set_active_profile_id(conn: sqlite3.Connection, profile_id: str) -> None:
    conn.execute(
        "INSERT INTO app_state(key, value) VALUES('active_profile_id', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (profile_id,),
    )


def get_active_profile(conn: sqlite3.Connection) -> sqlite3.Row | None:
    row = conn.execute("SELECT value FROM app_state WHERE key = 'active_profile_id'").fetchone()
    if row:
        profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (row["value"],)).fetchone()
        if profile:
            return profile
    return conn.execute("SELECT * FROM profiles ORDER BY created_at DESC LIMIT 1").fetchone()


def ensure_account(
    conn: sqlite3.Connection,
    profile_id: str,
    *,
    key_hint: str | None,
    display_name: str,
    account_type_hint: str = "spending",
    needs_classification: bool = False,
) -> str:
    if key_hint:
        existing = conn.execute(
            "SELECT id FROM accounts WHERE profile_id = ? AND key_hint = ?",
            (profile_id, key_hint),
        ).fetchone()
        if existing:
            return str(existing["id"])
    acc_id = uuid.uuid4().hex[:10]
    conn.execute(
        """
        INSERT INTO accounts(id, profile_id, key_hint, display_name, account_type, balance_paise, balance_checked_at, needs_classification)
        VALUES(?, ?, ?, ?, ?, 0, NULL, ?)
        """,
        (acc_id, profile_id, key_hint, display_name[:60], account_type_hint, 1 if needs_classification else 0),
    )
    return acc_id


def record_transaction(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    *,
    date_iso: str,
    amount_paise: int,
    direction: str,
    payee: str,
    category: str = "Other",
    utr: str | None = None,
    account_id: str | None = None,
    source: str = "typed",
    raw_note: str = "",
    receipt_file_path: str | None = None,
    force_keep_duplicate: bool = False,
    explicit_kind: str | None = None,
) -> dict[str, Any]:
    """Insert a transaction applying UTR-only auto-dedupe, self-transfer matching, and review prompts."""
    profile_id = str(profile["id"])
    existing_rows = conn.execute(
        "SELECT id, date_iso, amount_paise, direction, payee, utr, kind FROM transactions WHERE profile_id = ?",
        (profile_id,),
    ).fetchall()
    candidates = [
        TxCandidate(
            id=str(r["id"]),
            date_iso=str(r["date_iso"]),
            amount_paise=int(r["amount_paise"]),
            direction=str(r["direction"]),
            payee=str(r["payee"]),
            utr=r["utr"],
            kind=str(r["kind"]),
        )
        for r in existing_rows
    ]

    incoming = TxCandidate(
        id="new",
        date_iso=date_iso,
        amount_paise=amount_paise,
        direction=direction,
        payee=payee,
        utr=utr,
    )

    if not force_keep_duplicate:
        action, matched_id = check_duplicate(incoming, candidates)
        if action == "auto_merge" and matched_id:
            # Attach any newly learned info (account_id, receipt path) without creating a duplicate row.
            conn.execute(
                """
                UPDATE transactions
                SET account_id = COALESCE(account_id, ?),
                    receipt_file_path = COALESCE(receipt_file_path, ?)
                WHERE id = ?
                """,
                (account_id, receipt_file_path, matched_id),
            )
            return {"status": "merged", "tx_id": matched_id, "reason": "exact_utr_match"}
    else:
        action, matched_id = ("none", None)

    # Determine transaction kind & review reason
    review_reason: str | None = None
    review_ref_id: str | None = matched_id if action == "ask" else None
    kind = explicit_kind or ("income" if direction == "credit" else "expense")

    if explicit_kind is None:
        if is_card_bill_payment(payee) and direction == "debit":
            kind = "card_payment"
        elif is_upi_lite_topup(payee) and direction == "debit":
            kind = "pocket_topup"
        else:
            transfer_pair_id = find_matching_self_transfer(incoming, candidates)
            if transfer_pair_id:
                kind = "transfer"
                review_ref_id = transfer_pair_id
                conn.execute(
                    "UPDATE transactions SET kind = 'transfer', needs_review_reason = NULL, review_ref_id = ? WHERE id = ?",
                    (incoming.id, transfer_pair_id),
                )
            elif name_matches_user(payee, str(profile["user_name"])):
                review_reason = "possible_self_transfer"
            elif action == "ask":
                review_reason = "possible_duplicate"
            elif direction == "credit":
                review_reason = "confirm_income_save_first"

    tx_id = uuid.uuid4().hex[:12]
    conn.execute(
        """
        INSERT INTO transactions
        (id, profile_id, date_iso, amount_paise, direction, kind, payee, category, utr,
         account_id, source, worth_it, needs_review_reason, review_ref_id, raw_note, receipt_file_path, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
        """,
        (
            tx_id,
            profile_id,
            date_iso,
            amount_paise,
            direction,
            kind,
            payee[:120] or "Unknown",
            category[:40] or "Other",
            utr,
            account_id,
            source,
            review_reason,
            review_ref_id,
            raw_note[:500],
            receipt_file_path,
            _now_iso(),
        ),
    )

    # Fix pair link ID on matched transfer
    if kind == "transfer" and review_ref_id:
        conn.execute(
            "UPDATE transactions SET review_ref_id = ? WHERE id = ?",
            (tx_id, review_ref_id),
        )

    return {
        "status": "inserted",
        "tx_id": tx_id,
        "kind": kind,
        "needs_review_reason": review_reason,
    }


def _days_until(target_date_iso: str, from_date_iso: str) -> int:
    try:
        target = date.fromisoformat(target_date_iso)
        start = date.fromisoformat(from_date_iso)
        return max(1, (target - start).days)
    except ValueError:
        return 30


def get_or_lock_today_snapshot(conn: sqlite3.Connection, profile: sqlite3.Row) -> dict[str, Any]:
    """Fix today's allowed amount each morning. Mid-day spending shows '₹X over' and lowers tomorrow."""
    profile_id = str(profile["id"])
    today = today_iso()
    days_remaining = _days_until(str(profile["next_inflow_date"]), today)

    accounts = conn.execute("SELECT * FROM accounts WHERE profile_id = ?", (profile_id,)).fetchall()
    spending_balance = sum(
        int(a["balance_paise"])
        for a in accounts
        if str(a["account_type"]) in SPENDING_ACCOUNT_TYPES and not int(a["needs_classification"])
    )
    unbilled_cc = sum(
        int(r["amount_paise"])
        for r in conn.execute(
            """
            SELECT t.amount_paise FROM transactions t
            JOIN accounts a ON t.account_id = a.id
            WHERE t.profile_id = ? AND a.account_type = 'credit_card'
              AND t.kind = 'expense' AND t.direction = 'debit'
            """,
            (profile_id,),
        ).fetchall()
    )
    set_aside = int(profile["set_aside_paise"])

    spent_today = sum(
        int(r["amount_paise"])
        for r in conn.execute(
            """
            SELECT amount_paise FROM transactions
            WHERE profile_id = ? AND date_iso = ? AND kind = 'expense' AND direction = 'debit'
            """,
            (profile_id, today),
        ).fetchall()
    )

    # Current live pool excluding today's spending for establishing this morning's snapshot
    current_pool = compute_spendable_pool_paise(
        spending_accounts_balance_paise=spending_balance,
        set_aside_paise=set_aside,
        unbilled_credit_card_paise=unbilled_cc,
    )

    snap = conn.execute(
        "SELECT * FROM daily_snapshots WHERE profile_id = ? AND date_iso = ?",
        (profile_id, today),
    ).fetchone()
    if snap is None:
        pool_start = current_pool + spent_today
        opening = compute_opening_allowed_paise(pool_start, days_remaining)
        conn.execute(
            """
            INSERT INTO daily_snapshots(profile_id, date_iso, opening_allowed_paise, pool_start_paise, days_remaining)
            VALUES (?, ?, ?, ?, ?)
            """,
            (profile_id, today, opening, pool_start, days_remaining),
        )
        conn.commit()
    else:
        opening = int(snap["opening_allowed_paise"])
        pool_start = int(snap["pool_start_paise"])
        days_remaining = int(snap["days_remaining"])

    view = compute_daily_budget_view(
        opening_allowed_paise=opening,
        pool_start_of_day_paise=current_pool + spent_today,  # keeps today fixed, reflects mid-day Set aside / inflow in tomorrow's preview
        spent_today_paise=spent_today,
        days_remaining=days_remaining,
    )
    return {
        "view": view,
        "spending_balance_paise": spending_balance,
        "set_aside_paise": set_aside,
        "unbilled_cc_paise": unbilled_cc,
        "days_remaining": days_remaining,
        "oldest_balance_age_days": _oldest_balance_age_days(accounts),
        "has_balance_check": profile["last_balance_checked_at"] is not None,
    }


def _oldest_balance_age_days(accounts: list[sqlite3.Row]) -> int | None:
    spending_accs = [a for a in accounts if str(a["account_type"]) in SPENDING_ACCOUNT_TYPES]
    checked_dates: list[date] = []
    for a in spending_accs:
        raw = a["balance_checked_at"]
        if raw:
            try:
                checked_dates.append(date.fromisoformat(str(raw)[:10]))
            except ValueError:
                pass
    if not checked_dates:
        return None
    return max(0, (date.today() - min(checked_dates)).days)


def get_money_accounted_for(conn: sqlite3.Connection, profile: sqlite3.Row) -> dict[str, Any]:
    profile_id = str(profile["id"])
    has_check = profile["last_balance_checked_at"] is not None
    if not has_check:
        return compute_money_accounted_for(has_balance_check=False, tracked_change_paise=0, actual_change_paise=0)
    baseline = profile["opening_baseline_balance_paise"]
    accounts = conn.execute("SELECT * FROM accounts WHERE profile_id = ?", (profile_id,)).fetchall()
    current_spending = sum(
        int(a["balance_paise"])
        for a in accounts
        if str(a["account_type"]) in SPENDING_ACCOUNT_TYPES and not int(a["needs_classification"])
    )
    actual_change = current_spending - int(baseline or 0)
    rows = conn.execute(
        "SELECT direction, kind, amount_paise FROM transactions WHERE profile_id = ?",
        (profile_id,),
    ).fetchall()
    tracked_change = 0
    for r in rows:
        if r["kind"] in {"transfer", "card_payment", "pocket_topup"}:
            continue
        amt = int(r["amount_paise"])
        tracked_change += amt if r["direction"] == "credit" else -amt
    return compute_money_accounted_for(
        has_balance_check=True,
        tracked_change_paise=tracked_change,
        actual_change_paise=actual_change,
    )


def get_week_start_iso(d: date | None = None) -> str:
    ref = d or date.today()
    return (ref - timedelta(days=ref.weekday())).isoformat()
