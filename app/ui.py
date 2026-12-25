"""Lasto design system — flat matte obsidian, open-canvas hairlines, PhonePe/Slice/Cash App craft.

Zero ambient blobs, zero nested card soup, zero backend-model jargon in primary buttons.
All dynamic values MUST be escaped via e().
"""

from __future__ import annotations

import html
import math
from fastapi.responses import HTMLResponse


def e(val: object) -> str:
    return html.escape(str(val if val is not None else ""))


LOGO_SVG = """<svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
  <path d="M7 5v12.5a1.5 1.5 0 0 0 1.5 1.5H18" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="17.5" cy="7.5" r="2.2" fill="currentColor"/>
</svg>"""

NAV_ICONS = {
    "home": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5"/></svg>',
    "capture": '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>',
    "buy": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12M6 8h12M6 13h3a4 4 0 0 0 0-8M14 21l-5-8"/></svg>',
    "review": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3 8-8"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
}

CAT_META = {
    "food": ("#F59E0B", "rgba(245,158,11,0.12)", '<path d="M3 11h18M5 11v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7M8 11V7a4 4 0 0 1 8 0v4"/>'),
    "transport": ("#38BDF8", "rgba(56,189,248,0.12)", '<circle cx="7" cy="17" r="2"/><circle cx="17" cy="17" r="2"/><path d="M5 17H3v-5l2-5h12l2 5v5h-2m-8 0h6"/>'),
    "study": ("#A78BFA", "rgba(167,139,250,0.12)", '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>'),
    "bills": ("#FB7185", "rgba(251,113,133,0.12)", '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>'),
    "shopping": ("#818CF8", "rgba(129,140,248,0.12)", '<path d="M6 2L3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z"/><line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 0 1-8 0"/>'),
    "health": ("#34D399", "rgba(52,211,153,0.12)", '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>'),
    "income": ("#3CE38D", "rgba(60,227,141,0.12)", '<line x1="17" y1="7" x2="7" y2="17"/><polyline points="17 17 7 17 7 7"/>'),
    "transfer": ("#94A3B8", "rgba(148,163,184,0.10)", '<polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/>'),
    "other": ("#A1A1AA", "rgba(161,161,170,0.10)", '<circle cx="12" cy="12" r="9"/><path d="M12 8v4l2.5 2.5"/>'),
}


def upi_row_avatar(payee: str, category: str, kind: str = "expense", direction: str = "debit", account_label: str = "") -> str:
    """PhonePe / Slice / BHIM style 40px avatar with corner direction/rail badge."""
    is_transfer = kind in {"transfer", "card_payment", "pocket_topup"}
    is_lite = kind == "pocket_topup" or "lite" in account_label.lower()
    if is_transfer:
        fg, bg, path = CAT_META["transfer"]
        core = f'<div class="cat-icon" style="color:{fg};background:{bg};"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{path}</svg></div>'
        badge_cls, badge_svg = "rail-badge xfer", '<svg width="8" height="8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
    elif direction == "credit":
        initials = "".join(w[0] for w in (payee or "?").strip().split()[:2]).upper()[:2] or "?"
        core = f'<div class="cat-icon person" style="color:#3CE38D;background:rgba(60,227,141,0.12);font-size:13px;font-weight:700;">{e(initials)}</div>'
        badge_cls, badge_svg = "rail-badge in", '<svg width="8" height="8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M17 7L7 17M17 17H7V7"/></svg>'
    else:
        cat_key = (category or "other").strip().lower()
        if cat_key in CAT_META and cat_key != "other":
            fg, bg, path = CAT_META[cat_key]
            core = f'<div class="cat-icon" style="color:{fg};background:{bg};"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{path}</svg></div>'
        else:
            initials = "".join(w[0] for w in (payee or "?").strip().split()[:2]).upper()[:2] or "?"
            core = f'<div class="cat-icon person" style="color:#F5F4F0;background:#1A1A1F;font-size:13px;font-weight:700;">{e(initials)}</div>'
        if is_lite:
            badge_cls, badge_svg = "rail-badge lite", '<svg width="8" height="8" viewBox="0 0 24 24" fill="currentColor"><path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z"/></svg>'
        else:
            badge_cls, badge_svg = "rail-badge out", '<svg width="8" height="8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M7 17L17 7M7 7h10v10"/></svg>'
    return f'<div class="upi-avatar-wrap">{core}<span class="{badge_cls}">{badge_svg}</span></div>'


def render_radial_gauge(
    *,
    pct_remaining: int,
    is_over: bool,
    kicker: str,
    value_text: str,
    value_raw_rupees: int,
    sub_text: str,
) -> str:
    """Crisp 240-degree animated SVG arc gauge (no heavy blur halo)."""
    radius = 90
    circumference = 2 * math.pi * radius
    arc_len = circumference * (240.0 / 360.0)
    clamped = max(0, min(100, pct_remaining))
    fill_len = arc_len * (1.0 if is_over else (clamped / 100.0))
    dash_offset = arc_len - fill_len
    stroke_color = "#F7B731" if is_over else ("#3CE38D" if clamped >= 45 else "#F5F4F0")
    kicker_cls = "gauge-kicker over" if is_over else "gauge-kicker"
    val_cls = "gauge-val over" if is_over else "gauge-val"
    prefix = "" if is_over else "₹"
    suffix = " over" if is_over else ""

    return f"""
    <div class="gauge-wrap">
      <svg class="gauge-svg" viewBox="0 0 220 190" aria-hidden="true">
        <g transform="rotate(150 110 110)">
          <circle cx="110" cy="110" r="{radius}" fill="none" stroke="rgba(255,255,255,0.08)"
                  stroke-width="9" stroke-linecap="round"
                  stroke-dasharray="{arc_len:.2f} {circumference:.2f}"/>
          <circle class="gauge-arc" cx="110" cy="110" r="{radius}" fill="none"
                  stroke="{stroke_color}" stroke-width="9" stroke-linecap="round"
                  stroke-dasharray="{arc_len:.2f} {circumference:.2f}"
                  stroke-dashoffset="{arc_len:.2f}"
                  data-target-offset="{dash_offset:.2f}"/>
        </g>
      </svg>
      <div class="gauge-center">
        <div class="{kicker_cls}">{e(kicker)}</div>
        <div class="{val_cls}" data-count-target="{value_raw_rupees}" data-prefix="{prefix}" data-suffix="{suffix}">{e(value_text)}</div>
        <div class="gauge-sub">{e(sub_text)}</div>
      </div>
    </div>"""


def render_mini_ring(percent: int | None, *, size: int = 38) -> str:
    """Compact circular SVG trust ring (dashed when pending check)."""
    r = (size - 6) / 2
    c = 2 * math.pi * r
    center = size / 2
    if percent is None:
        return (
            f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" class="mini-ring" aria-hidden="true">'
            f'<circle cx="{center}" cy="{center}" r="{r:.1f}" fill="none" stroke="rgba(255,255,255,0.16)" '
            f'stroke-width="2.8" stroke-dasharray="3 4"/></svg>'
        )
    clamped = max(0, min(100, percent))
    offset = c * (1 - clamped / 100.0)
    color = "#3CE38D" if clamped >= 85 else "#F7B731"
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" class="mini-ring" aria-hidden="true">'
        f'<circle cx="{center}" cy="{center}" r="{r:.1f}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="3"/>'
        f'<circle class="mini-ring-fill" cx="{center}" cy="{center}" r="{r:.1f}" fill="none" '
        f'stroke="{color}" stroke-width="3" stroke-linecap="round" '
        f'transform="rotate(-90 {center} {center})" '
        f'stroke-dasharray="{c:.2f}" stroke-dashoffset="{offset:.2f}"/>'
        f'<text x="{center}" y="{center + 3.5}" text-anchor="middle" fill="#F5F4F0" '
        f'font-family="IBM Plex Mono, monospace" font-size="9.5" font-weight="600">{clamped}</text></svg>'
    )


def render_page(
    title: str,
    body_html: str,
    *,
    active_tab: str = "",
    is_demo: bool = False,
    show_nav: bool = True,
    auto_refresh_sec: int | None = None,
    extra_script: str = "",
) -> HTMLResponse:
    refresh_tag = (
        f'<meta http-equiv="refresh" content="{auto_refresh_sec}">'
        if auto_refresh_sec
        else ""
    )
    demo_banner = (
        """<div class="demo-strip">
          <div class="demo-strip-inner">
            <span><span class="dot"></span>Demo profile</span>
            <a href="/onboarding">My data →</a>
          </div>
        </div>"""
        if is_demo
        else ""
    )
    nav_html = ""
    if show_nav:
        def _tab(href: str, label: str, key: str) -> str:
            cls = "dock-btn active" if active_tab == key else "dock-btn"
            return f'<a class="{cls}" href="{href}" aria-label="{label}">{NAV_ICONS[key]}<span>{label}</span></a>'

        add_cls = "dock-add active" if active_tab == "capture" else "dock-add"
        nav_html = f"""
        <nav class="dock-wrap" aria-label="Primary navigation">
          <div class="dock">
            {_tab("/", "Home", "home")}
            {_tab("/buy", "Buy?", "buy")}
            <a class="{add_cls}" href="/capture" aria-label="Add spend">{NAV_ICONS["capture"]}</a>
            {_tab("/review", "Review", "review")}
          </div>
        </nav>"""

    doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#08080A">
  {refresh_tag}
  <title>{e(title)}</title>
  <link rel="manifest" href="/manifest.webmanifest">
  <link rel="icon" href="/static/icon-192.png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Instrument+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --bg: #08080A;
      --s1: #121215;
      --s2: #1A1A1F;
      --s3: #24242A;
      --line: rgba(255, 255, 255, 0.068);
      --line-hi: rgba(255, 255, 255, 0.14);
      --ink: #F5F4F0;
      --ink-2: #9A9AA3;
      --ink-3: #64646D;
      --pos: #3CE38D;
      --pos-bg: rgba(60, 227, 141, 0.11);
      --warn: #F7B731;
      --warn-bg: rgba(247, 183, 49, 0.11);
      --err: #FF6B6B;
      --err-bg: rgba(255, 107, 107, 0.11);
      --font-ui: "Instrument Sans", ui-sans-serif, -apple-system, BlinkMacSystemFont, sans-serif;
      --font-num: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
      --ease: cubic-bezier(0.22, 1, 0.36, 1);
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    html, body {{ margin: 0; padding: 0; background: var(--bg); color: var(--ink); }}
    body {{
      font-family: var(--font-ui);
      font-size: 14px;
      line-height: 1.4;
      padding-bottom: 108px;
      -webkit-font-smoothing: antialiased;
    }}
    .mono {{ font-family: var(--font-num); font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }}
    a {{ color: inherit; text-decoration: none; }}

    @keyframes rise {{
      from {{ opacity: 0; transform: translateY(8px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    @keyframes pulseRing {{
      0% {{ transform: scale(1); opacity: 0.55; }}
      100% {{ transform: scale(2.05); opacity: 0; }}
    }}
    @keyframes pulseDot {{
      0%, 100% {{ transform: scale(1); opacity: 1; }}
      50% {{ transform: scale(1.45); opacity: 0.45; }}
    }}
    .anim {{ animation: rise 380ms var(--ease) both; }}
    .d1 {{ animation-delay: 35ms; }}
    .d2 {{ animation-delay: 75ms; }}
    .d3 {{ animation-delay: 115ms; }}
    .d4 {{ animation-delay: 155ms; }}
    @media (prefers-reduced-motion: reduce) {{
      .anim, .gauge-arc, .pulse-ring, .tl-dot {{ animation: none !important; transition: none !important; }}
    }}

    /* Demo strip */
    .demo-strip {{ background: #111114; border-bottom: 1px solid var(--line); }}
    .demo-strip-inner {{
      max-width: 460px; margin: 0 auto; padding: 7px 18px;
      display: flex; justify-content: space-between; align-items: center;
      font-size: 11.5px; color: var(--ink-2); font-weight: 500;
    }}
    .demo-strip .dot {{
      display: inline-block; width: 6px; height: 6px; border-radius: 50%;
      background: var(--warn); margin-right: 7px; vertical-align: middle;
    }}
    .demo-strip a {{ color: var(--ink); font-weight: 600; }}

    main {{ max-width: 460px; margin: 0 auto; padding: 14px 18px 24px; }}

    /* Topbar */
    .topbar {{
      display: flex; align-items: center; justify-content: space-between;
      margin-bottom: 10px;
    }}
    .brand {{ display: flex; align-items: center; gap: 8px; }}
    .brand-icon {{
      width: 28px; height: 28px; border-radius: 9px;
      background: var(--s2); display: grid; place-items: center; color: var(--ink);
    }}
    .brand-title {{ font-size: 15.5px; font-weight: 700; letter-spacing: -0.025em; }}
    .avatar-btn {{
      width: 32px; height: 32px; border-radius: 50%;
      background: var(--s2); color: var(--ink);
      display: grid; place-items: center;
      font-size: 12.5px; font-weight: 700;
      border: 1px solid var(--line-hi);
      transition: transform 120ms var(--ease);
    }}
    .avatar-btn:active {{ transform: scale(0.93); }}
    .ghost-link {{
      font-size: 12px; font-weight: 600; color: var(--ink-2);
      padding: 5px 11px; border-radius: 999px;
      border: 1px solid var(--line);
    }}

    /* Headings */
    h1 {{ font-size: 24px; font-weight: 700; letter-spacing: -0.035em; margin: 0 0 4px; line-height: 1.15; }}
    .section-head {{
      display: flex; justify-content: space-between; align-items: baseline;
      margin: 24px 0 6px; padding-bottom: 6px;
      border-bottom: 1px solid var(--line);
    }}
    .section-title {{
      font-size: 11px; font-weight: 600; text-transform: uppercase;
      letter-spacing: 0.08em; color: var(--ink-3); margin: 0;
    }}
    .sub-group-label {{
      font-size: 11px; font-weight: 600; color: var(--ink-3);
      padding: 12px 0 4px; display: flex; justify-content: space-between;
    }}
    .sub {{ color: var(--ink-2); font-size: 13px; }}
    .micro {{ color: var(--ink-3); font-size: 11.5px; }}

    /* Radial Arc Hero */
    .gauge-wrap {{
      position: relative; width: 220px; height: 178px;
      margin: 2px auto 0; display: grid; place-items: center;
    }}
    .gauge-svg {{ width: 220px; height: 190px; }}
    .gauge-arc {{ transition: stroke-dashoffset 760ms var(--ease); }}
    .gauge-center {{
      position: absolute; top: 50px; left: 0; right: 0;
      text-align: center; pointer-events: none;
    }}
    .gauge-kicker {{
      font-size: 10.5px; font-weight: 600; letter-spacing: 0.1em;
      text-transform: uppercase; color: var(--ink-3);
    }}
    .gauge-kicker.over {{ color: var(--warn); }}
    .gauge-val {{
      font-family: var(--font-num); font-size: 38px; font-weight: 600;
      letter-spacing: -0.045em; line-height: 1.1; margin: 4px 0 4px;
    }}
    .gauge-val.over {{ font-size: 30px; color: var(--warn); }}
    .gauge-sub {{ font-size: 11.5px; color: var(--ink-2); }}

    .hero-pills {{
      display: flex; justify-content: center; gap: 14px;
      margin: -2px 0 14px; font-size: 12px; color: var(--ink-3);
    }}
    .hero-pills strong {{ color: var(--ink-2); font-family: var(--font-num); font-weight: 600; }}

    /* Inline open-canvas key metrics (zero thick cards!) */
    .metric-row {{
      display: grid; grid-template-columns: 1fr 1fr;
      border-top: 1px solid var(--line); border-bottom: 1px solid var(--line);
      margin-top: 4px;
    }}
    .metric-link {{
      padding: 12px 2px; display: block;
      transition: opacity 120ms ease;
    }}
    .metric-link:active {{ opacity: 0.72; }}
    .metric-link + .metric-link {{
      border-left: 1px solid var(--line); padding-left: 16px;
    }}
    .money-k {{ font-size: 11px; color: var(--ink-3); }}
    .money-v {{ font-family: var(--font-num); font-size: 18px; font-weight: 600; margin-top: 2px; }}

    /* Open-canvas compact rows (Trust / Promise / Quick Buy?) */
    .strip-link {{
      display: flex; align-items: center; gap: 12px;
      padding: 12px 0; border-bottom: 1px solid var(--line);
      transition: opacity 120ms ease;
    }}
    .strip-link:active {{ opacity: 0.72; }}
    .mini-ring {{ flex-shrink: 0; }}
    .mini-ring-fill {{ transition: stroke-dashoffset 660ms var(--ease); }}
    .strip-body {{ flex: 1; min-width: 0; }}
    .strip-title {{ font-size: 13.5px; font-weight: 600; color: var(--ink); }}
    .strip-sub {{ font-size: 11.5px; color: var(--ink-3); margin-top: 1px; }}

    /* PhonePe / Slice / BHIM style open-canvas transaction rows */
    .upi-avatar-wrap {{ position: relative; width: 40px; height: 40px; flex-shrink: 0; }}
    .cat-icon {{ width: 40px; height: 40px; border-radius: 13px; display: grid; place-items: center; flex-shrink: 0; }}
    .cat-icon.person {{ border-radius: 50%; }}
    .rail-badge {{
      position: absolute; right: -2px; bottom: -2px;
      width: 16px; height: 16px; border-radius: 50%;
      background: #141418; border: 1.5px solid var(--bg);
      display: grid; place-items: center; color: var(--ink-2);
    }}
    .rail-badge.in {{ color: var(--pos); }}
    .rail-badge.xfer {{ color: #94A3B8; }}
    .rail-badge.lite {{ color: var(--warn); }}

    .upi-date-head {{
      display: flex; justify-content: space-between; align-items: baseline;
      padding: 14px 0 4px;
      font-size: 11.5px; font-weight: 600; color: var(--ink-3);
    }}
    .upi-date-head:first-child {{ padding-top: 8px; }}
    .upi-row {{
      display: flex; align-items: center; justify-content: space-between;
      gap: 12px; padding: 11px 0;
      border-bottom: 1px solid rgba(255, 255, 255, 0.055);
    }}
    .upi-row:last-child {{ border-bottom: none; }}
    .upi-left {{ display: flex; align-items: center; gap: 12px; min-width: 0; flex: 1; }}
    .upi-mid {{ min-width: 0; flex: 1; }}
    .upi-title {{
      font-size: 14.5px; font-weight: 600; color: var(--ink);
      letter-spacing: -0.01em;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .upi-meta {{
      font-size: 12px; color: var(--ink-3); margin-top: 2px;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .upi-right {{ text-align: right; flex-shrink: 0; }}
    .upi-amt {{
      font-family: var(--font-num); font-size: 14.5px; font-weight: 600;
      color: var(--ink); letter-spacing: -0.02em;
    }}
    .upi-amt.credit {{ color: var(--pos); }}
    .upi-amt.muted {{ color: var(--ink-2); font-weight: 500; }}
    .upi-status {{
      font-size: 10.5px; color: var(--ink-3); margin-top: 2px;
      display: inline-flex; align-items: center; gap: 3px; justify-content: flex-end;
    }}
    .upi-status.verified {{ color: var(--pos); }}

    /* Compact open-canvas review rows */
    .open-row {{
      padding: 11px 0; border-bottom: 1px solid var(--line);
    }}
    .open-row:last-child {{ border-bottom: none; }}
    .open-row-top {{
      display: flex; justify-content: space-between; align-items: baseline; gap: 8px;
      margin-bottom: 8px; font-size: 13.5px;
    }}

    /* Underlined tab bar (PhonePe / Linear style — replaces chunky pills!) */
    .underline-tabs {{
      display: flex; gap: 18px; overflow-x: auto; scrollbar-width: none;
      border-bottom: 1px solid var(--line); margin-bottom: 18px;
    }}
    .underline-tabs::-webkit-scrollbar {{ display: none; }}
    .utab {{
      position: relative; padding: 10px 0 11px; flex-shrink: 0;
      background: transparent; border: none; width: auto; height: auto;
      font-family: var(--font-ui); font-size: 13.5px; font-weight: 500;
      color: var(--ink-3); border-radius: 0; cursor: pointer;
    }}
    .utab.active {{ color: var(--ink); font-weight: 600; }}
    .utab.active::after {{
      content: ""; position: absolute; left: 0; right: 0; bottom: -1px;
      height: 2px; background: var(--ink); border-radius: 2px;
    }}
    .pane {{ display: none; }}
    .pane.active {{ display: block; animation: rise 220ms var(--ease) both; }}

    /* Buttons & chips */
    .btn, button {{
      display: inline-flex; justify-content: center; align-items: center; gap: 7px;
      width: 100%; height: 44px; padding: 0 15px;
      border-radius: 12px; border: 1px solid transparent;
      background: var(--ink); color: #08080A;
      font-family: var(--font-ui); font-size: 14px; font-weight: 650;
      cursor: pointer; transition: transform 110ms var(--ease), opacity 110ms ease;
    }}
    .btn:active, button:active {{ transform: scale(0.98); opacity: 0.9; }}
    .btn-secondary {{
      background: var(--s2); color: var(--ink); border: 1px solid var(--line-hi);
    }}
    .btn-chip {{
      width: auto; height: 30px; padding: 0 12px; border-radius: 999px;
      font-size: 12px; font-weight: 600;
      background: var(--s2); color: var(--ink-2); border: 1px solid var(--line);
    }}
    .btn-chip.primary {{ background: var(--ink); color: #08080A; border-color: var(--ink); }}
    .btn-chip.pos {{ background: var(--pos-bg); color: var(--pos); border-color: rgba(60,227,141,0.3); }}
    .btn-chip.warn {{ background: var(--warn-bg); color: var(--warn); border-color: rgba(247,183,49,0.3); }}
    .chip-row {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}

    /* Form controls */
    .field {{ margin-top: 12px; }}
    label {{ display: block; font-size: 11.5px; font-weight: 500; color: var(--ink-2); margin-bottom: 5px; }}
    input, select, textarea {{
      width: 100%; height: 42px; padding: 0 12px;
      border-radius: 11px; border: 1px solid var(--line-hi);
      background: var(--s1); color: var(--ink);
      font-family: var(--font-ui); font-size: 14px;
    }}
    input:focus, select:focus {{ outline: none; border-color: rgba(245,244,240,0.45); }}
    .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .form-section {{ padding: 12px 0 16px; border-bottom: 1px solid var(--line); }}
    .form-section:last-of-type {{ border-bottom: none; }}
    .form-kicker {{
      font-size: 10.5px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.08em; color: var(--ink-3); margin-bottom: 2px;
    }}

    /* Accessible hidden native file input inside custom dropzone */
    .file-hidden {{
      position: absolute; width: 1px; height: 1px; opacity: 0; overflow: hidden;
    }}
    .drop-label {{
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      border: 1.5px dashed var(--line-hi); border-radius: 16px;
      padding: 28px 16px; text-align: center; background: var(--s1);
      cursor: pointer; margin: 0;
      transition: border-color 140ms ease, background 140ms ease;
    }}
    .drop-label:active {{ background: var(--s2); }}
    .drop-icon {{
      width: 42px; height: 42px; border-radius: 13px; margin-bottom: 10px;
      background: var(--s2); color: var(--ink);
      display: grid; place-items: center;
    }}
    .drop-title {{ font-size: 14.5px; font-weight: 600; color: var(--ink); }}
    .drop-sub {{ font-size: 12px; color: var(--ink-3); margin-top: 3px; }}

    /* Voice mic stage */
    .mic-stage {{ position: relative; height: 168px; display: grid; place-items: center; }}
    .pulse-ring {{
      position: absolute; width: 80px; height: 80px; border-radius: 50%;
      border: 1.5px solid var(--err); opacity: 0; pointer-events: none;
    }}
    .mic-stage.recording .pulse-ring {{ animation: pulseRing 1.6s var(--ease) infinite; }}
    .mic-stage.recording .pulse-ring.r2 {{ animation-delay: 0.45s; }}
    .mic-stage.recording .pulse-ring.r3 {{ animation-delay: 0.9s; }}
    .mic-btn {{
      position: relative; z-index: 2;
      width: 80px; height: 80px; border-radius: 50%; padding: 0;
      background: var(--ink); color: #08080A; border: none;
      display: grid; place-items: center;
    }}
    .mic-btn.recording {{ background: var(--err); color: #fff; }}
    .mic-hint {{ font-size: 13.5px; color: var(--ink-2); text-align: center; min-height: 20px; }}

    /* Buy? open-canvas calculator (Cash App / Wise style) */
    .big-input-wrap {{
      display: flex; align-items: center; justify-content: center; gap: 4px;
      padding: 20px 0 12px;
    }}
    .big-rupee {{ font-family: var(--font-num); font-size: 32px; color: var(--ink-3); }}
    .big-input {{
      width: auto; max-width: 220px; height: auto; padding: 0;
      background: transparent; border: none; color: var(--ink);
      font-family: var(--font-num); font-size: 50px; font-weight: 600;
      letter-spacing: -0.045em; text-align: left;
    }}
    .big-input:focus {{ border: none; outline: none; }}
    .big-input::placeholder {{ color: #36363D; }}

    .cmp-block {{ padding: 18px 0 4px; border-top: 1px solid var(--line); margin-top: 18px; }}
    .cmp-row {{ margin-bottom: 12px; }}
    .cmp-row:last-child {{ margin-bottom: 0; }}
    .cmp-top {{ display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 6px; }}
    .cmp-track {{ height: 7px; border-radius: 999px; background: var(--s2); overflow: hidden; }}
    .cmp-bar {{ height: 100%; border-radius: 999px; background: var(--ink); transition: width 360ms var(--ease); }}
    .cmp-bar.soft {{ background: #52525B; }}

    /* Balance rows w/ inline ₹ prefix */
    .bal-row {{
      display: flex; align-items: center; justify-content: space-between;
      gap: 12px; padding: 11px 0; border-bottom: 1px solid var(--line);
    }}
    .bal-row:last-child {{ border-bottom: none; }}
    .bal-input-wrap {{
      position: relative; width: 124px; flex-shrink: 0;
    }}
    .bal-prefix {{
      position: absolute; left: 10px; top: 50%; transform: translateY(-50%);
      color: var(--ink-3); font-family: var(--font-num); font-size: 13.5px; pointer-events: none;
    }}
    .bal-input {{
      height: 36px; padding: 0 10px 0 24px; text-align: right;
      font-family: var(--font-num); font-weight: 600;
    }}

    /* Split preview (Inflow tab) */
    .split-preview {{
      display: grid; grid-template-columns: 1fr 1fr;
      border-top: 1px solid var(--line); border-bottom: 1px solid var(--line);
      margin-top: 14px; padding: 12px 0;
    }}
    .split-preview > div + div {{ border-left: 1px solid var(--line); padding-left: 14px; }}

    /* Timeline (Receipt scan status — clean pulsing dot) */
    .timeline {{ display: flex; align-items: center; gap: 8px; margin: 12px 0 18px; font-size: 11.5px; }}
    .tl-step {{ display: flex; align-items: center; gap: 6px; color: var(--ink-3); font-weight: 500; }}
    .tl-step.done {{ color: var(--pos); }}
    .tl-step.active {{ color: var(--ink); }}
    .tl-dot {{ width: 7px; height: 7px; border-radius: 50%; background: var(--s3); }}
    .tl-step.done .tl-dot {{ background: var(--pos); }}
    .tl-step.active .tl-dot {{ background: var(--warn); animation: pulseDot 1.1s ease-in-out infinite; }}
    .tl-line {{ flex: 1; height: 1px; background: var(--line-hi); }}

    /* Icon-only circular rating buttons (Worth it? — zero payee truncation!) */
    .rate-btn {{
      width: 34px; height: 34px; border-radius: 50%; padding: 0;
      background: var(--s2); color: var(--ink-3);
      border: 1px solid var(--line); flex-shrink: 0;
      display: grid; place-items: center;
      transition: transform 110ms var(--ease), background 120ms ease, color 120ms ease;
    }}
    .rate-btn:active {{ transform: scale(0.9); }}
    .rate-btn.yes-on {{ background: var(--pos-bg); color: var(--pos); border-color: rgba(60,227,141,0.35); }}
    .rate-btn.no-on {{ background: var(--warn-bg); color: var(--warn); border-color: rgba(247,183,49,0.35); }}

    /* Full-width 3-column outcome control (Kept | Partial | Missed) */
    .outcome-bar {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; margin-top: 14px;
    }}
    .outcome-btn {{
      height: 38px; padding: 0 8px; border-radius: 10px;
      background: var(--s2); color: var(--ink-2);
      border: 1px solid var(--line); font-size: 13px; font-weight: 600;
    }}
    .outcome-btn.kept {{ color: var(--pos); border-color: rgba(60,227,141,0.22); }}
    .outcome-btn.partial {{ color: var(--warn); border-color: rgba(247,183,49,0.22); }}

    /* Quiet vertical dot history for past promises */
    .hist-row {{
      display: flex; align-items: center; justify-content: space-between;
      gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--line);
      font-size: 13px;
    }}
    .hist-row:last-child {{ border-bottom: none; }}
    .hist-left {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
    .hist-dot {{ width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; background: var(--ink-3); }}
    .hist-dot.kept {{ background: var(--pos); }}
    .hist-dot.partial {{ background: var(--warn); }}
    .hist-txt {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--ink-2); }}

    /* Pool total strip at bottom of Balances */
    .pool-sum {{
      display: flex; justify-content: space-between; align-items: baseline;
      padding: 12px 0 4px; font-size: 13px; color: var(--ink-2);
    }}
    .pool-sum strong {{ font-family: var(--font-num); font-size: 16px; color: var(--ink); }}

    /* Receipt slip KV rows */
    .kv-row {{
      display: flex; justify-content: space-between; align-items: baseline; gap: 12px;
      padding: 10px 0; border-bottom: 1px solid var(--line); font-size: 13px;
    }}
    .kv-row:last-child {{ border-bottom: none; }}
    .kv-k {{ color: var(--ink-3); flex-shrink: 0; }}
    .kv-v {{ font-weight: 500; text-align: right; word-break: break-word; }}

    .pill {{
      display: inline-flex; align-items: center; padding: 2px 8px;
      border-radius: 999px; font-size: 10.5px; font-weight: 600;
      background: var(--s2); color: var(--ink-2);
    }}
    .pill.ok {{ background: var(--pos-bg); color: var(--pos); }}
    .pill.warn {{ background: var(--warn-bg); color: var(--warn); }}
    .pill.err {{ background: var(--err-bg); color: var(--err); }}

    .toast {{
      background: var(--s2); border-left: 3px solid var(--pos); color: var(--ink);
      border-radius: 10px; padding: 9px 12px; font-size: 12.5px; margin-bottom: 12px;
    }}
    .inline-feats {{
      display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px;
      font-size: 11.5px; color: var(--ink-2); margin: 10px 0 12px;
    }}
    .feat-dot {{ width: 3px; height: 3px; border-radius: 50%; background: var(--ink-3); }}

    details {{ margin-top: 14px; }}
    summary {{ cursor: pointer; color: var(--ink-3); font-size: 12px; font-weight: 600; }}
    pre {{
      background: #040405; border: 1px solid var(--line); border-radius: 10px;
      padding: 10px; overflow-x: auto; font-size: 11px; font-family: var(--font-num);
      margin-top: 8px; white-space: pre-wrap; word-break: break-word; color: #a1a1aa;
    }}

    /* Floating glass pill dock */
    .dock-wrap {{
      position: fixed; left: 0; right: 0; bottom: calc(12px + env(safe-area-inset-bottom));
      display: flex; justify-content: center; z-index: 40; pointer-events: none;
    }}
    .dock {{
      pointer-events: auto; display: flex; align-items: center; gap: 6px;
      padding: 6px 8px; border-radius: 999px;
      background: rgba(18, 18, 22, 0.90);
      backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
      border: 1px solid rgba(255, 255, 255, 0.11);
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55);
    }}
    .dock-btn {{
      display: flex; flex-direction: column; align-items: center; gap: 2px;
      min-width: 60px; padding: 6px 10px; border-radius: 999px;
      font-size: 10px; font-weight: 600; color: var(--ink-3);
      transition: color 140ms ease, background 140ms ease, transform 110ms var(--ease);
    }}
    .dock-btn.active {{ color: var(--ink); background: rgba(255, 255, 255, 0.08); }}
    .dock-btn:active {{ transform: scale(0.94); }}
    .dock-add {{
      width: 46px; height: 46px; border-radius: 50%;
      background: var(--ink); color: #08080A;
      display: grid; place-items: center; margin: 0 2px;
      transition: transform 110ms var(--ease);
    }}
    .dock-add:active {{ transform: scale(0.92); }}
    .dock-add.active {{ background: var(--pos); }}

    form.inline {{ display: inline; margin: 0; }}
    .or-line {{
      display: flex; align-items: center; gap: 10px;
      color: var(--ink-3); font-size: 10.5px; text-transform: uppercase;
      letter-spacing: 0.08em; margin: 16px 0 8px;
    }}
    .or-line::before, .or-line::after {{ content: ""; flex: 1; height: 1px; background: var(--line); }}
    .empty {{ padding: 20px 0; text-align: center; color: var(--ink-3); font-size: 13px; }}
    .link-subtle {{ color: var(--ink-2); font-size: 11.5px; font-weight: 600; }}
    .foot-note {{ margin-top: 22px; text-align: center; font-size: 11px; color: var(--ink-3); }}
  </style>
</head>
<body>
  {demo_banner}
  <main>
    {body_html}
  </main>
  {nav_html}
  <script>
    if ("serviceWorker" in navigator) {{
      navigator.serviceWorker.register("/sw.js").catch(function(err) {{
        console.warn("SW register failed:", err);
      }});
    }}
    window.requestAnimationFrame(function() {{
      document.querySelectorAll('.gauge-arc').forEach(function(el) {{
        const target = el.getAttribute('data-target-offset');
        if (target !== null) el.style.strokeDashoffset = target;
      }});
      document.querySelectorAll('[data-count-target]').forEach(function(el) {{
        const end = parseInt(el.getAttribute('data-count-target'), 10);
        if (isNaN(end) || end <= 0) return;
        const prefix = el.getAttribute('data-prefix') || '';
        const suffix = el.getAttribute('data-suffix') || '';
        const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (reduce) return;
        const start = performance.now();
        const dur = 500;
        function tick(now) {{
          const t = Math.min(1, (now - start) / dur);
          const eased = 1 - Math.pow(1 - t, 3);
          el.textContent = prefix + Math.round(end * eased).toLocaleString('en-IN') + suffix;
          if (t < 1) requestAnimationFrame(tick);
        }}
        requestAnimationFrame(tick);
      }});
    }});
  </script>
  {extra_script}
</body>
</html>"""
    return HTMLResponse(doc)
