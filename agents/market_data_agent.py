import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from tools.market_tools import get_stock_data
from models import MarketAnalysis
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
        "summary": {"type": "string"},
        "key_observations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "key_observations"],
    "additionalProperties": False,
}


def _fallback(p: dict) -> dict:
    """Plain result built from Python-computed values when Claude's output is unusable."""
    return {
        "summary": (f"{p['ticker']} is trading at ${p['price']}, in the {p['price_position_label']} of its "
                    f"52-week range: {p['distance_from_high_pct']}% below the high and "
                    f"{p['gain_from_low_pct']}% above the low."),
        "key_observations": [
            f"52-week range ${p['fifty_two_week_low']} – ${p['fifty_two_week_high']}",
            f"Volume {p['volume']:,} ({p['volume_context']})",
            f"Market cap tier: {p['market_cap_tier']}",
        ],
    }


def run_market_agent(ticker: str) -> MarketAnalysis:
    ticker = validate_ticker(ticker)
    logger.info(f"Running market agent for {ticker}")

    # Step 1: fetch real data
    stock_data = get_stock_data(ticker)

    # Step 2: Python builds rigid payload — no raw data to Claude
    price_position_pct = round(
        (stock_data.price - stock_data.fifty_two_week_low) /
        (stock_data.fifty_two_week_high - stock_data.fifty_two_week_low) * 100, 1
    ) if (stock_data.fifty_two_week_high - stock_data.fifty_two_week_low) != 0 else 50

    volume_context = "elevated" if stock_data.volume > 50000000 else "normal"

    market_cap = stock_data.market_cap or 0
    if market_cap > 1e12:
        market_cap_tier = "mega-cap"
    elif market_cap > 1e10:
        market_cap_tier = "large-cap"
    else:
        market_cap_tier = "mid-cap"

    payload = {
        "ticker": ticker,
        "price": stock_data.price,
        "volume": stock_data.volume,
        "volume_context": volume_context,
        "fifty_two_week_high": stock_data.fifty_two_week_high,
        "fifty_two_week_low": stock_data.fifty_two_week_low,
        "price_position_pct": price_position_pct,
        "price_position_label": (
            "upper range" if price_position_pct > 66 else
            "middle range" if price_position_pct > 33 else
            "lower range"
        ),
        "market_cap": market_cap,
        "market_cap_tier": market_cap_tier,
        "distance_from_high_pct": round(
            (stock_data.fifty_two_week_high - stock_data.price) /
            stock_data.fifty_two_week_high * 100, 1
        ),
        "gain_from_low_pct": round(
            (stock_data.price - stock_data.fifty_two_week_low) /
            stock_data.fifty_two_week_low * 100, 1
        )
    }

    # Step 3: load prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()
        
    # Step 4: Claude formats only — receives structured payload
    output_schema = """{
  "summary": "2-3 sentences describing only what the data shows",
  "key_observations": ["fact 1", "fact 2", "fact 3"]
}"""

    user_message = f"""Format this pre-calculated market data into the required JSON structure.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    # Step 5: structured JSON from Claude (advisory language stripped), or a plain fallback
    parsed = call_claude_json(client, system_prompt, user_message, SCHEMA, f"market_agent_{ticker}") \
        or _fallback(payload)

    # Step 6: build validated result
    analysis = MarketAnalysis(
        ticker=ticker,
        summary=parsed["summary"],
        key_observations=parsed["key_observations"],
        timestamp=datetime.now()
    )

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=analysis.model_dump_json()
    )

    logger.info(f"Market agent complete for {ticker}")
    return analysis


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_market_agent(ticker)
    print(f"\n{result.summary}")
    for obs in result.key_observations:
        print(f"  • {obs}")