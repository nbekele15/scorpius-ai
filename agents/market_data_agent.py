import os
import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.market_tools import get_stock_data
from models import MarketAnalysis
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis

logger = get_logger(__name__)

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_market_agent(ticker: str) -> MarketAnalysis:
    """
    Fetches market data for a ticker and uses Claude to analyze it.
    Returns a validated MarketAnalysis object.
    """
    ticker = validate_ticker(ticker)
    logger.info(f"Running market agent for {ticker}")

    # Step 1: fetch real data
    stock_data = get_stock_data(ticker)

    # Step 2: load the system prompt
    with open("prompts/market_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: send data to Claude for analysis
    user_message = f"""Here is the current market data for {ticker}:

Price: ${stock_data.price}
Volume: {stock_data.volume:,}
52-Week High: ${stock_data.fifty_two_week_high}
52-Week Low: ${stock_data.fifty_two_week_low}
Market Cap: ${stock_data.market_cap:,.0f}

Provide your analysis in this exact JSON format and nothing else:
{{
  "summary": "2-3 sentence summary",
  "key_observations": ["observation 1", "observation 2", "observation 3"]
}}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()

    # Clean up in case Claude wraps it in markdown code fences
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()

    parsed = json.loads(raw_text)

    # Step 4: validate Claude's output
    analysis = MarketAnalysis(
        ticker=ticker,
        summary=parsed["summary"],
        key_observations=parsed["key_observations"],
        timestamp=datetime.now()
    )

    # Step 5: write to audit log
    log_analysis(
        ticker=ticker,
        data_used=stock_data.model_dump(),
        analysis=analysis.model_dump_json()
    )

    logger.info(f"Analysis complete for {ticker}")
    return analysis


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_market_agent(ticker)

    print("\n" + "="*50)
    print(f"MARKET ANALYSIS: {result.ticker}")
    print("="*50)
    print(f"\n{result.summary}\n")
    print("Key Observations:")
    for obs in result.key_observations:
        print(f"  • {obs}")
    print(f"\nGenerated: {result.timestamp}")
    print("="*50)