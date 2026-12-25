"""Unit tests for Lasto's pure deterministic domain layer."""

from __future__ import annotations

from app.domain import format_inr, parse_inr_to_paise
from app.domain.daily_budget import (
    compute_daily_budget_view,
    compute_opening_allowed_paise,
    compute_spendable_pool_paise,
    format_before_you_buy,
)
from app.domain.parsing import (
    extract_utr,
    infer_account_type_hint,
    normalize_account_key,
    normalize_status,
    parse_receipt_datetime,
)
from app.domain.rules import (
    TxCandidate,
    check_duplicate,
    compute_money_accounted_for,
    find_matching_self_transfer,
    name_matches_user,
)


def test_parse_inr_to_paise_handles_real_app_formats() -> None:
    assert parse_inr_to_paise("385") == 38500
    assert parse_inr_to_paise("991.76") == 99176
    assert parse_inr_to_paise("1,110") == 111000
    assert parse_inr_to_paise("₹2,000.5") == 200050
    assert parse_inr_to_paise("-50") is None
    assert parse_inr_to_paise("") is None


def test_format_inr_indian_grouping() -> None:
    assert format_inr(111000) == "₹1,110"
    assert format_inr(99176) == "₹991.76"
    assert format_inr(12345600) == "₹1,23,456"
    assert format_inr(-30000) == "-₹300"


def test_normalize_real_upi_accounts_and_dates() -> None:
    assert normalize_account_key("State Bank Of India - 1969") == "sbi-1969"
    assert normalize_account_key("State Bank of India 1969") == "sbi-1969"
    assert normalize_account_key("slice CC xx3171") == "slice-cc-3171"
    assert infer_account_type_hint("slice CC xx3171") == "credit_card"
    assert infer_account_type_hint("UPI Lite wallet") == "upi_lite_pocket"

    assert parse_receipt_datetime("02:28 PM, 25 Jul 2026", fallback_date_iso="2026-12-25") == "2026-07-25"
    assert parse_receipt_datetime("19 Dec '26, 10:20 pm", fallback_date_iso="2026-12-25") == "2026-12-19"
    assert parse_receipt_datetime("06:25 pm on 12 Dec 2026", fallback_date_iso="2026-12-25") == "2026-12-12"
    assert parse_receipt_datetime("24 Dec 2026, 5:04 PM", fallback_date_iso="2026-12-25") == "2026-12-24"
    assert normalize_status("Paid Successfully") == "completed"
    assert normalize_status("SUCCESSFUL") == "completed"
    assert normalize_status("Failed") == "failed"
    assert extract_utr("UPI/DR/635882243575/LIFESTYLE/HDFC") == "635882243575"


def test_morning_locked_daily_budget_and_tomorrow_preview() -> None:
    pool = compute_spendable_pool_paise(
        spending_accounts_balance_paise=900000,  # ₹7,000 + ₹2,000 pooled
        set_aside_paise=350000,
        unbilled_credit_card_paise=0,
    )
    assert pool == 550000  # ₹5,500
    opening = compute_opening_allowed_paise(pool, days_remaining=11)
    assert opening == 50000  # ₹500/day

    view = compute_daily_budget_view(
        opening_allowed_paise=opening,
        pool_start_of_day_paise=pool,
        spent_today_paise=80000,  # ₹800
        days_remaining=11,
    )
    assert view.is_over is True
    assert view.remaining_today_paise == -30000  # ₹300 over
    assert view.tomorrow_preview_paise == 47000  # ₹470 tomorrow


def test_before_you_buy_is_pure_arithmetic() -> None:
    out = format_before_you_buy(purchase_paise=200000, days_until_next_inflow=11, cycle_days=30)
    assert out["per_day_now_paise"] == 18200
    assert out["per_day_after_paise"] == 6700
    assert "₹2,000 now costs ₹182 a day for 11 days; after payday, about ₹67 a day over 30." == out["sentence"]


def test_dedupe_auto_merges_only_on_utr_match() -> None:
    existing = [
        TxCandidate(id="1", date_iso="2026-12-25", amount_paise=2000, direction="debit", payee="Chai", utr="111122223333"),
    ]
    # Exact UTR match -> auto merge
    same_utr = TxCandidate(id="2", date_iso="2026-12-25", amount_paise=2000, direction="debit", payee="Chai stall", utr="111122223333")
    assert check_duplicate(same_utr, existing) == ("auto_merge", "1")
    # Same amount + same date, NO UTR match -> ask (two ₹20 chais can both be real!)
    two_chais = TxCandidate(id="3", date_iso="2026-12-25", amount_paise=2000, direction="debit", payee="Chai", utr=None)
    assert check_duplicate(two_chais, existing) == ("ask", "1")


def test_self_transfer_and_own_name_detection() -> None:
    assert name_matches_user("ARITRO HALDER", "Aritro Halder") is True
    assert name_matches_user("LIFE STYLE INTERNATIONAL PVT LTD", "Aritro Halder") is False

    existing = [
        TxCandidate(id="a", date_iso="2026-12-25", amount_paise=500000, direction="debit", payee="Own Bank"),
    ]
    incoming = TxCandidate(id="b", date_iso="2026-12-25", amount_paise=500000, direction="credit", payee="Own Bank")
    assert find_matching_self_transfer(incoming, existing) == "a"


def test_money_accounted_for_shows_pending_before_check() -> None:
    assert compute_money_accounted_for(has_balance_check=False, tracked_change_paise=0, actual_change_paise=0)["label"] == "Pending check"
    verified = compute_money_accounted_for(has_balance_check=True, tracked_change_paise=90000, actual_change_paise=100000)
    assert verified["percent"] == 90
    assert "₹100 unlogged" in str(verified["label"])


def test_normalize_audio_mime_strips_codec_params() -> None:
    from app.sarvam_client import normalize_audio_mime

    assert normalize_audio_mime("audio/webm;codecs=opus") == "audio/webm"
    assert normalize_audio_mime("audio/mp4; codecs=mp4a.40.2") == "audio/mp4"
    assert normalize_audio_mime("audio/ogg;codecs=opus") == "audio/ogg"
    assert normalize_audio_mime("unknown/type") == "audio/webm"
