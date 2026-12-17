import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.market_tools import get_stock_data
from models import MarketAnalysis
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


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

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        thinking={"type": "between_tools"},
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = "".join(b.text for b in response.content if b.type == "text").strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()

    # Step 5: validate output — strip any advisory language
    raw_text = validate_output(raw_text, context=f"market_agent_{ticker}")

    parsed = json.loads(raw_text)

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