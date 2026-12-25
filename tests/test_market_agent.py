import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest
from unittest.mock import patch, MagicMock
from agents.market_data_agent import run_market_agent
from tools.market_tools import get_stock_data
from models import StockData
from utils.input_validator import validate_ticker


# ─── Input Validator Tests ───────────────────────────────

def test_validate_ticker_uppercase():
    assert validate_ticker("aapl") == "AAPL"

def test_validate_ticker_strips_whitespace():
    assert validate_ticker("  MSFT  ") == "MSFT"

def test_validate_ticker_invalid_raises():
    with pytest.raises(ValueError):
        validate_ticker("")

def test_validate_ticker_too_long_raises():
    with pytest.raises(ValueError):
        validate_ticker("TOOLONGTICKER")


# ─── StockData Model Tests ────────────────────────────────

def test_stock_data_model_valid():
    data = StockData(
        ticker="AAPL",
        price=275.15,
        volume=52000000,
        fifty_two_week_high=317.40,
        fifty_two_week_low=195.07,
        market_cap=4275929874432.0
    )
    assert data.ticker == "AAPL"
    assert data.price == 275.15

def test_stock_data_model_optional_market_cap():
    data = StockData(
        ticker="AAPL",
        price=275.15,
        volume=52000000,
        fifty_two_week_high=317.40,
        fifty_two_week_low=195.07
    )
    assert data.market_cap is None


# ─── Market Tools Tests ───────────────────────────────────

@patch("tools.market_tools.yf.Ticker")
def test_get_stock_data_returns_stock_data(mock_ticker):
    mock_info = {
        "currentPrice": 275.15,
        "volume": 52000000,
        "fiftyTwoWeekHigh": 317.40,
        "fiftyTwoWeekLow": 195.07,
        "marketCap": 4275929874432.0
    }
    mock_ticker.return_value.info = mock_info

    result = get_stock_data("AAPL")

    assert isinstance(result, StockData)
    assert result.ticker == "AAPL"
    assert result.price == 275.15


@patch("tools.market_tools.yf.Ticker")
def test_get_stock_data_missing_price_raises(mock_ticker):
    mock_ticker.return_value.info = {}

    with pytest.raises(ValueError):
        get_stock_data("AAPL")


# ─── Market Agent Tests ───────────────────────────────────

@patch("agents.market_data_agent.client")
@patch("tools.market_tools.yf.Ticker")
def test_run_market_agent_returns_analysis(mock_ticker, mock_client):
    mock_info = {
        "currentPrice": 275.15,
        "volume": 52000000,
        "fiftyTwoWeekHigh": 317.40,
        "fiftyTwoWeekLow": 195.07,
        "marketCap": 4275929874432.0
    }
    mock_ticker.return_value.info = mock_info

    mock_response = MagicMock()
    mock_response.content = [MagicMock()]
    mock_response.content[0].type = "text"
    mock_response.stop_reason = "end_turn"
    mock_response.content[0].text = '''
    {
        "summary": "AAPL is trading at $275.15 near the upper range.",
        "key_observations": [
            "Price near 52-week high",
            "Volume normal",
            "Large cap stability"
        ]
    }
    '''
    mock_client.messages.create.return_value = mock_response

    result = run_market_agent("AAPL")

    assert result.ticker == "AAPL"
    assert isinstance(result.summary, str)
    assert isinstance(result.key_observations, list)
    assert len(result.key_observations) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])