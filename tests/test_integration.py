"""Integration tests across Lasto routes, Demo Mode, CSV UTR dedupe, and Weekly Review."""

from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

import app.db as db_module
from app.main import app


def _reset_db(tmp_path: Path, monkeypatch) -> TestClient:
    db_file = tmp_path / "test_lasto.db"
    monkeypatch.setattr(db_module, "DB_PATH", db_file)
    db_module.init_db(db_file)
    return TestClient(app, follow_redirects=False)


def test_full_demo_and_core_flows(tmp_path: Path, monkeypatch) -> None:
    c = _reset_db(tmp_path, monkeypatch)

    # First visit redirects to onboarding
    r = c.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"

    # Onboarding page renders Live Demo button
    onb = c.get("/onboarding")
    assert onb.status_code == 200 and "Try Live Demo" in onb.text

    # Start Live Demo
    r = c.post("/demo/start")
    assert r.status_code == 303

    # Home renders pooled ₹9,000, ₹3,500 Set aside, grouped review sections, and date-grouped activity
    home = c.get("/")
    assert home.status_code == 200
    assert "Demo profile" in home.text
    assert "₹9,000" in home.text
    assert "₹3,500" in home.text
    assert "Accounts" in home.text
    assert "Duplicate?" in home.text
    assert "Own account?" in home.text
    assert "Today" in home.text

    # Before you buy is pure arithmetic (no AI)
    buy = c.get("/buy?amount=2000&item=Shoes")
    assert buy.status_code == 200
    assert "zero AI" in buy.text
    assert "₹2,000 now costs ₹182 a day for 11 days" in buy.text

    # CSV import auto-merges exact UTR match (635882243575 exists in demo seed)
    csv_bytes = (
        "Date,Narration,Debit,Credit\n"
        "2026-12-25,UPI/DR/635882243575/CANTEEN/SBI,140,\n"
        "2026-12-25,UPI/DR/999888777666/METRO/SBI,45,\n"
    ).encode("utf-8")
    imp = c.post("/capture/statement", files={"statement": ("stmt.csv", csv_bytes, "text/csv")})
    assert imp.status_code == 303
    assert "Imported+1+new,+merged+1+exact+UTR+matches" in imp.headers["location"]

    # Weekly review renders Worth it?, balance check, and active promise
    rev = c.get("/review")
    assert rev.status_code == 200
    assert "Kept" in rev.text and "Partial" in rev.text and "Missed" in rev.text
    assert "Worth it?" in rev.text

    # Confirm tomorrow preview updates on mid-day confirmed inflow while today's fixed amount stays locked
    import re
    before_home = c.get("/").text
    assert "Fixed <strong>₹500</strong>" in before_home
    m_before = re.search(r"≈ ₹([\d,]+) tmrw", before_home)
    assert m_before is not None
    tmrw_before = int(m_before.group(1).replace(",", ""))
    inc = c.post("/capture/income", data={"amount": "1000", "set_aside_add": "0", "source_label": "Refund"})
    assert inc.status_code == 303
    after_home = c.get("/").text
    assert "Fixed <strong>₹500</strong>" in after_home
    m_after = re.search(r"≈ ₹([\d,]+) tmrw", after_home)
    assert m_after is not None
    tmrw_after = int(m_after.group(1).replace(",", ""))
    assert tmrw_after == tmrw_before + 100
    assert "Skip" in after_home or "Inflows" not in after_home
