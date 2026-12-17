import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.technical_tools import get_technical_indicators
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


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

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        thinking={"type": "between_tools"},
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = "".join(b.text for b in response.content if b.type == "text").strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    raw_text = validate_output(raw_text, context=f"technical_agent_{ticker}")
    result = json.loads(raw_text)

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