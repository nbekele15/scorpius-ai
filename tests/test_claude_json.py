import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from unittest.mock import MagicMock, patch

from utils.claude_json import call_claude_json
from utils.output_validator import sanitize_strings

SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}},
          "required": ["summary"], "additionalProperties": False}


def _client(text, stop_reason="end_turn"):
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    response.stop_reason = stop_reason
    client = MagicMock()
    client.messages.create.return_value = response
    return client


# ─── call_claude_json ─────────────────────────────────────

def test_valid_json_returns_dict():
    assert call_claude_json(_client('{"summary": "Price is up."}'), "sys", "msg", SCHEMA, "t") == {"summary": "Price is up."}

def test_sends_structured_output_schema():
    client = _client('{"summary": "ok"}')
    call_claude_json(client, "sys", "msg", SCHEMA, "t")
    kwargs = client.messages.create.call_args.kwargs
    assert kwargs["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}

def test_truncated_returns_none():
    assert call_claude_json(_client('{"summary": "Price is', "max_tokens"), "sys", "msg", SCHEMA, "t") is None

def test_refusal_returns_none():
    assert call_claude_json(_client("", "refusal"), "sys", "msg", SCHEMA, "t") is None

def test_malformed_json_returns_none():
    assert call_claude_json(_client('Here you go: {"summary": "x",}'), "sys", "msg", SCHEMA, "t") is None

def test_non_object_json_returns_none():
    assert call_claude_json(_client('["a", "b"]'), "sys", "msg", SCHEMA, "t") is None

def test_banned_phrase_removed_and_json_intact():
    text = '{"summary": "Price is up. Investors should buy now. Volume is normal."}'
    result = call_claude_json(_client(text), "sys", "msg", SCHEMA, "t")
    assert result == {"summary": "Price is up. Volume is normal."}


# ─── sanitize_strings ─────────────────────────────────────

def test_sanitize_nested_and_drops_emptied_list_items():
    data = {"obs": ["RSI is 72.", "Consider waiting for a pullback."],
            "nested": {"note": "Trend is up. You might add here."}, "count": 3, "flag": True}
    assert sanitize_strings(data) == {"obs": ["RSI is 72."], "nested": {"note": "Trend is up."},
                                      "count": 3, "flag": True}


# ─── Agent fallbacks: a None from Claude still yields a full, correct result ───

@patch("agents.technical_agent.call_claude_json", return_value=None)
@patch("agents.technical_agent.get_technical_indicators")
def test_technical_fallback(mock_ind, _):
    mock_ind.return_value = {"rsi": 72.0, "macd": 1.2, "macd_signal": 0.8, "macd_crossover": "Bullish",
                             "sma20": 190.0, "sma50": 180.0, "trend": "Uptrend", "above_sma20": True,
                             "above_sma50": True, "current_price": 200.0}
    from agents.technical_agent import run_technical_agent
    r = run_technical_agent("AAPL")
    assert r["technical_rating"] == "Bullish"
    assert r["rsi_value"] == 72.0 and r["summary"] and len(r["key_observations"]) == 3

@patch("agents.risk_agent.call_claude_json", return_value=None)
@patch("agents.risk_agent.get_risk_metrics")
def test_risk_fallback(mock_risk, _):
    mock_risk.return_value = {"volatility_annual": 55, "beta": 1.2, "sharpe_ratio": -0.2, "max_drawdown": -35,
                              "current_drawdown": -10, "volatility_trend": "Rising",
                              "volatility_30d": 50, "volatility_90d": 45, "annual_return": -5}
    from agents.risk_agent import run_risk_agent
    r = run_risk_agent("AAPL")
    assert r["risk_rating"] == "High"
    assert r["summary"] and len(r["risk_flags"]) == 3

@patch("agents.macro_agent.call_claude_json", return_value=None)
@patch("agents.macro_agent.get_macro_data")
def test_macro_fallback(mock_macro, _):
    mock_macro.return_value = {"vix": 25, "yield_curve": -0.3, "sp500_5d_change": -2, "yield_10y": 4.1,
                               "yield_2y": 4.4, "sp500": 5000, "dxy": 104}
    from agents.macro_agent import run_macro_agent
    r = run_macro_agent()
    assert r["macro_environment"] == "Risk-Off" and r["yield_curve_status"] == "Inverted"
    assert r["summary"] and len(r["key_observations"]) == 3

@patch("agents.report_agent.call_claude_json", return_value=None)
def test_report_fallback(_):
    market = MagicMock(summary="AAPL trades at $200.", key_observations=["x"])
    results = {
        "ticker": "AAPL", "timestamp": "2026-12-24T00:00:00", "elapsed_seconds": 5, "market": market,
        "sentiment": {"sentiment_score": "Bullish", "summary": "News is positive.", "risk_flags": ["Lawsuit pending"]},
        "technical": {"technical_rating": "Neutral", "summary": "Mixed indicators."},
        "macro": {"macro_environment": "Risk-On", "summary": "Calm markets."},
        "risk": {"risk_rating": "Low", "summary": "Low volatility.", "risk_flags": []},
    }
    from agents.report_agent import run_report_agent
    r = run_report_agent(results)
    assert "sentiment Bullish" in r["executive_summary"]
    assert r["key_findings"] == ["News is positive.", "Mixed indicators.", "Low volatility."]
    assert r["areas_of_concern"] == ["Lawsuit pending"]
    assert r["macro_context"] == "Calm markets." and "research purposes" in r["disclaimer"]
