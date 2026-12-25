import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from tools.technical_tools import get_technical_indicators
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import build_payload
from utils.claude_json import call_claude_json

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SCHEMA = {
    "type": "object",
    "properties": {
        "technical_rating": {"type": "string", "enum": ["Bullish", "Neutral", "Bearish"]},
        "summary": {"type": "string"},
        "key_observations": {"type": "array", "items": {"type": "string"}},
        "rsi_interpretation": {"type": "string"},
    },
    "required": ["technical_rating", "summary", "key_observations", "rsi_interpretation"],
    "additionalProperties": False,
}


def _fallback(p: dict) -> dict:
    """Plain result built from Python-computed values when Claude's output is unusable."""
    return {
        "technical_rating": p["technical_rating"],
        "summary": (f"{p['ticker']} technicals rate {p['technical_rating']} with "
                    f"{p['bullish_signal_count']}/{p['total_signals']} bullish signals. "
                    f"RSI is {p['rsi']} ({p['rsi_interpretation']}) and the trend is {p['trend']}."),
        "key_observations": [
            f"MACD crossover: {p['macd_crossover']}",
            f"Price is {'above' if p['above_sma20'] else 'below'} the 20-day SMA ({p['sma20']})",
            f"Price is {'above' if p['above_sma50'] else 'below'} the 50-day SMA ({p['sma50']})",
        ],
        "rsi_interpretation": p["rsi_interpretation"],
    }


def run_technical_agent(ticker: str) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running technical agent for {ticker}")

    # Step 1: fetch indicators
    indicators = get_technical_indicators(ticker)

    # Step 2: Python determines all ratings deterministically
    rsi = indicators.get("rsi", 50)

    if rsi is None or str(rsi) == "nan":
        rsi = 50
        rsi_interpretation = "Unavailable"
        rsi_zone = "neutral"
    elif rsi < 25:
        rsi_interpretation = "Deeply Oversold"
        rsi_zone = "deeply_oversold"
    elif rsi < 35:
        rsi_interpretation = "Oversold"
        rsi_zone = "oversold"
    elif rsi < 50:
        rsi_interpretation = "Neutral-Bearish"
        rsi_zone = "neutral_bearish"
    elif rsi < 65:
        rsi_interpretation = "Neutral-Bullish"
        rsi_zone = "neutral_bullish"
    elif rsi < 75:
        rsi_interpretation = "Overbought"
        rsi_zone = "overbought"
    else:
        rsi_interpretation = "Deeply Overbought"
        rsi_zone = "deeply_overbought"

    # Python determines technical rating
    macd_bullish = indicators.get("macd_crossover") == "Bullish"
    trend_bullish = indicators.get("trend") == "Uptrend"
    rsi_bullish = rsi > 50
    above_sma20 = indicators.get("above_sma20", False)
    above_sma50 = indicators.get("above_sma50", False)

    bull_signals = sum([macd_bullish, trend_bullish, rsi_bullish, above_sma20, above_sma50])

    if bull_signals >= 4:
        technical_rating = "Bullish"
    elif bull_signals <= 1:
        technical_rating = "Bearish"
    else:
        technical_rating = "Neutral"

    # Step 3: build rigid payload
    payload = {
        "ticker": ticker,
        "current_price": indicators.get("current_price"),
        "rsi": round(float(rsi), 2),
        "rsi_interpretation": rsi_interpretation,
        "rsi_zone": rsi_zone,
        "macd": indicators.get("macd"),
        "macd_signal": indicators.get("macd_signal"),
        "macd_crossover": indicators.get("macd_crossover"),
        "sma20": indicators.get("sma20"),
        "sma50": indicators.get("sma50"),
        "trend": indicators.get("trend"),
        "above_sma20": indicators.get("above_sma20"),
        "above_sma50": indicators.get("above_sma50"),
        "technical_rating": technical_rating,
        "bullish_signal_count": bull_signals,
        "total_signals": 5
    }

    # Step 4: load universal formatter prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "technical_rating": "Bullish | Neutral | Bearish",
  "summary": "2-3 sentences describing only what the indicators show",
  "key_observations": ["observation 1", "observation 2", "observation 3"],
  "rsi_interpretation": "Overbought | Neutral | Oversold"
}"""

    user_message = f"""Format this pre-calculated technical data into the required JSON structure.
The technical_rating field is mathematically determined — use it exactly as provided.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    result = call_claude_json(client, system_prompt, user_message, SCHEMA, f"technical_agent_{ticker}") \
        or _fallback(payload)

    # Override with Python calculated values
    result["technical_rating"] = technical_rating
    result["rsi_value"] = round(float(rsi), 2)
    result["rsi_interpretation"] = rsi_interpretation

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Technical agent complete for {ticker}: {technical_rating}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_technical_agent(ticker)
    print(f"\nRating: {result['technical_rating']}")
    print(f"RSI: {result['rsi_value']} — {result['rsi_interpretation']}")
    print(f"{result['summary']}")