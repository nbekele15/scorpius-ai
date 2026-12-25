import sys
import os
import json
import sqlite3
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest

import database.db as db
from utils.pdf_export import render_pdf

TRICKY = "Price < 50-day MA & RSI > 70 — “overbought” <b>not markup</b> ✓ 日本"

ANALYSIS_RESPONSE = {
    "success": True,
    "ticker": "AAPL",
    "generated_at": "2026-12-24T10:15:00",
    "elapsed_seconds": 12.3,
    "report": {
        "executive_summary": TRICKY,
        "key_findings": ["Finding one", TRICKY],
        "areas_of_concern": ["Elevated volatility"],
        "macro_context": "Yield curve inverted.",
        "disclaimer": "For research purposes only.",
    },
    "agent_scores": {"sentiment": "Bullish", "technical": "Neutral", "macro": "Risk-Off", "risk": "High"},
}

OPTIONS_RESPONSE = {
    "success": True,
    "ticker": "AAPL",
    "generated_at": "2026-12-24T10:20:00",
    "contract": {"strike": 180.0, "direction": "put", "action": "buy", "days_to_exp": 30,
                 "current_price": 190.5, "required_move_pct": 5.5, "expected_move_pct": 7.1},
    "analysis": {
        "signal_score": "Bearish", "historical_probability": "34%", "edge_ratio": 1.3,
        "edge_rating": "Moderate", "bottom_line": TRICKY,
        "signal_breakdown": {
            "sentiment": {"aligned": True, "note": "Negative news flow"},
            "rsi": {"aligned": False, "note": TRICKY},
        },
        "time_decay_note": "Theta accelerates inside 21 days.",
        "key_conflict": "Technicals disagree with sentiment",
        "alternatives": [{"strike": 175, "days": 45, "historical_probability": 28,
                          "edge_ratio": 1.6, "edge_rating": "Strong", "best": True}],
        "opposite_context": [{"strike": 200, "days": 30, "historical_probability": None,
                              "edge_ratio": 0.8, "edge_rating": "Weak"}],
        "opposite_direction": "call",
    },
    "agent_scores": {"sentiment": "Bearish", "technical": "Neutral", "macro": "Risk-Off", "risk": "High"},
    "disclaimer": "For research purposes only.",
}

SELL_RESPONSE = json.loads(json.dumps(OPTIONS_RESPONSE))
SELL_RESPONSE["contract"]["action"] = "sell"
SELL_RESPONSE["analysis"].update({
    "credit_received": 2.15, "breakeven_price": 177.85, "assignment_risk": "Low",
    "expire_worthless_probability": 71, "loss_profile": "Undefined below breakeven",
    "alternatives": [], "opposite_context": [],
})


def _record(kind, resp, rid=1):
    return {"id": rid, "ticker": resp["ticker"], "timestamp": resp["generated_at"],
            "response": resp, "stored_hash": db.canonical_hash(resp)}


# ─── Renderer ─────────────────────────────────────────────

@pytest.mark.parametrize("kind,resp", [("analysis", ANALYSIS_RESPONSE),
                                       ("options", OPTIONS_RESPONSE),
                                       ("options", SELL_RESPONSE)])
def test_render_pdf_produces_pdf(kind, resp):
    pdf = render_pdf(kind, _record(kind, resp), client_ref="Jane Doe & Co <acct 123>",
                     advisor="A. Smith", exported_by="user1")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000


def test_render_pdf_handles_missing_fields():
    pdf = render_pdf("options", _record("options", {"ticker": "X", "generated_at": ""}))
    assert pdf.startswith(b"%PDF")


def test_render_pdf_rejects_unknown_kind():
    with pytest.raises(ValueError):
        render_pdf("bogus", _record("analysis", ANALYSIS_RESPONSE))


def test_canonical_hash_ignores_key_order():
    a = {"x": 1, "y": {"b": 2, "a": [1, 2]}}
    b = {"y": {"a": [1, 2], "b": 2}, "x": 1}
    assert db.canonical_hash(a) == db.canonical_hash(b)
    assert db.canonical_hash(a) != db.canonical_hash({"x": 2, "y": {"b": 2, "a": [1, 2]}})


# ─── DB + endpoint ────────────────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.initialize_db()
    import api
    api.app.config["TESTING"] = True
    return api.app.test_client()


def _save_analysis():
    aid = db.save_analysis("AAPL", {"ticker": "AAPL", "sentiment": {}, "technical": {},
                                    "macro": {}, "risk": {}, "elapsed_seconds": 1})
    h = db.save_analysis_snapshot(aid, ANALYSIS_RESPONSE)
    return aid, h


def test_export_analysis_returns_pdf_and_logs(client):
    aid, h = _save_analysis()
    res = client.post(f"/export/analysis/{aid}", json={"client_ref": "  Jane   Doe ", "advisor": "x" * 500})
    assert res.status_code == 200
    assert res.mimetype == "application/pdf"
    assert res.data.startswith(b"%PDF")
    assert f"_analysis_" in res.headers["Content-Disposition"]
    assert res.headers["Content-Disposition"].endswith(f'_{aid}.pdf"')

    conn = sqlite3.connect(db.DB_PATH)
    row = conn.execute("SELECT kind, record_id, client_ref, advisor, pdf_sha256 FROM exports").fetchone()
    conn.close()
    assert row[0] == "analysis" and row[1] == aid
    assert row[2] == "Jane Doe"
    assert len(row[3]) == 120
    assert len(row[4]) == 64


def test_export_options_returns_pdf(client):
    rid, h = db.save_options_brief("AAPL", {"historical_probability": "34%"},
                                   {"strike": 180.0, "direction": "put"},
                                   response=OPTIONS_RESPONSE, action="buy")
    assert h == db.canonical_hash(OPTIONS_RESPONSE)
    res = client.post(f"/export/options/{rid}")
    assert res.status_code == 200
    assert res.data.startswith(b"%PDF")


def test_snapshot_is_write_once(client):
    aid, _ = _save_analysis()
    with pytest.raises(ValueError):
        db.save_analysis_snapshot(aid, {"tampered": True})


def test_export_tampered_record_is_refused(client):
    aid, _ = _save_analysis()
    tampered = dict(ANALYSIS_RESPONSE, ticker="MSFT")
    conn = sqlite3.connect(db.DB_PATH)
    conn.execute("UPDATE analyses SET response_json = ? WHERE id = ?", (json.dumps(tampered), aid))
    conn.commit()
    conn.close()
    res = client.post(f"/export/analysis/{aid}")
    assert res.status_code == 409


def test_export_missing_or_legacy_record_is_404(client):
    assert client.post("/export/analysis/9999").status_code == 404
    assert client.post("/export/bogus/1").status_code == 404
    legacy_id = db.save_analysis("AAPL", {"ticker": "AAPL", "elapsed_seconds": 1})  # no snapshot
    assert client.post(f"/export/analysis/{legacy_id}").status_code == 404


def test_migration_adds_columns_to_old_schema(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE analyses (id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL,
        timestamp TEXT NOT NULL, market_summary TEXT, sentiment_score TEXT, technical_rating TEXT,
        macro_environment TEXT, risk_rating TEXT, full_output TEXT, elapsed_seconds REAL)""")
    conn.execute("""CREATE TABLE options_briefs (id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL,
        timestamp TEXT NOT NULL, strike REAL, direction TEXT, days_to_exp INTEGER, current_price REAL,
        required_move_pct REAL, historical_probability REAL, edge_ratio REAL, edge_rating TEXT,
        signal_score TEXT, bottom_line TEXT, key_conflict TEXT, full_output TEXT)""")
    conn.execute("INSERT INTO analyses (ticker, timestamp) VALUES ('OLD', '2025-01-01')")
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "DB_PATH", str(path))
    db.initialize_db()
    db.initialize_db()  # idempotent

    conn = sqlite3.connect(path)
    a_cols = {r[1] for r in conn.execute("PRAGMA table_info(analyses)")}
    o_cols = {r[1] for r in conn.execute("PRAGMA table_info(options_briefs)")}
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    old_row = conn.execute("SELECT ticker FROM analyses").fetchone()
    conn.close()
    assert {"response_json", "content_hash"} <= a_cols
    assert {"response_json", "content_hash", "action", "analysis_id"} <= o_cols
    assert "exports" in tables
    assert old_row == ("OLD",)
