"""Pure deterministic daily budget & 'Before you buy' arithmetic.

Zero AI is ever used here.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain import format_inr

SPENDING_ACCOUNT_TYPES = {"spending", "cash_pocket", "upi_lite_pocket"}


@dataclass(frozen=True)
class DailyBudgetView:
    opening_allowed_paise: int
    spent_today_paise: int
    remaining_today_paise: int  # negative means "over"
    is_over: bool
    tomorrow_preview_paise: int
    days_remaining: int
    pool_paise: int


def compute_spendable_pool_paise(
    *,
    spending_accounts_balance_paise: int,
    set_aside_paise: int,
    unbilled_credit_card_paise: int = 0,
) -> int:
    """Pool all spending accounts, exclude user-chosen 'Set aside' and unbilled card claims."""
    return spending_accounts_balance_paise - set_aside_paise - unbilled_credit_card_paise


def compute_opening_allowed_paise(pool_paise: int, days_remaining: int) -> int:
    """Integer floor division for the morning-locked daily amount (never floats)."""
    safe_days = max(1, days_remaining)
    if pool_paise <= 0:
        return 0
    return pool_paise // safe_days


def compute_daily_budget_view(
    *,
    opening_allowed_paise: int,
    pool_start_of_day_paise: int,
    spent_today_paise: int,
    days_remaining: int,
) -> DailyBudgetView:
    """Compute today's fixed-morning view and tomorrow's preview.

    Example: pool_start = ₹5,500, days = 11 -> opening = ₹500.
    Spend ₹800 today -> remaining = -₹300 ('₹300 over'), tomorrow = (5500 - 800) / 10 = ₹470.
    """
    remaining_today = opening_allowed_paise - spent_today_paise
    pool_end_of_day = pool_start_of_day_paise - spent_today_paise
    tomorrow_days = max(1, days_remaining - 1)
    tomorrow_preview = max(0, pool_end_of_day // tomorrow_days)
    return DailyBudgetView(
        opening_allowed_paise=opening_allowed_paise,
        spent_today_paise=spent_today_paise,
        remaining_today_paise=remaining_today,
        is_over=remaining_today < 0,
        tomorrow_preview_paise=tomorrow_preview,
        days_remaining=max(1, days_remaining),
        pool_paise=pool_end_of_day,
    )


def format_before_you_buy(
    *,
    purchase_paise: int,
    days_until_next_inflow: int,
    cycle_days: int = 30,
) -> dict[str, str | int]:
    """Pure arithmetic daily-cost framing — never advice, never probabilities.

    Example output:
    "₹2,000 now costs ₹182 a day for 11 days; after payday, about ₹67 a day over 30."
    """
    safe_days = max(1, days_until_next_inflow)
    safe_cycle = max(1, cycle_days)
    # Round to nearest rupee (HALF_UP) for crisp human readability
    per_day_now_rupees = (purchase_paise + (safe_days * 100) // 2) // (safe_days * 100)
    per_day_after_rupees = (purchase_paise + (safe_cycle * 100) // 2) // (safe_cycle * 100)

    per_day_now_paise = per_day_now_rupees * 100
    per_day_after_paise = per_day_after_rupees * 100

    day_word = "day" if safe_days == 1 else "days"
    sentence = (
        f"{format_inr(purchase_paise)} now costs {format_inr(per_day_now_paise)} a day "
        f"for {safe_days} {day_word}; after payday, about {format_inr(per_day_after_paise)} "
        f"a day over {safe_cycle}."
    )
    return {
        "purchase_paise": purchase_paise,
        "days_now": safe_days,
        "cycle_days": safe_cycle,
        "per_day_now_paise": per_day_now_paise,
        "per_day_after_paise": per_day_after_paise,
        "sentence": sentence,
    }
