import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.technical_tools import get_technical_indicators
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_technical_agent(ticker: str) -> dict:
    """
    Calculates technical indicators for a ticker and uses
    Claude to interpret them.
    """
    ticker = validate_ticker(ticker)
    logger.info(f"Running technical agent for {ticker}")

    # Step 1: calculate indicators
    indicators = get_technical_indicators(ticker)

    # Step 2: load prompt
    with open("prompts/technical_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: send to Claude
    user_message = f"""Here are the technical indicators for {ticker}:

Current Price: ${indicators['current_price']}
RSI (14-day): {indicators['rsi']}
MACD: {indicators['macd']}
MACD Signal: {indicators['macd_signal']}
MACD Crossover: {indicators['macd_crossover']}
SMA20: ${indicators['sma20']}
SMA50: ${indicators['sma50']}
Trend: {indicators['trend']}
Price above SMA20: {indicators['above_sma20']}
Price above SMA50: {indicators['above_sma50']}

Analyze these indicators and respond in the JSON format specified."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    result = json.loads(raw_text)
    result["rsi_value"] = indicators["rsi"]

    # Step 4: audit log
    log_analysis(
        ticker=ticker,
        data_used=indicators,
        analysis=json.dumps(result)
    )

    logger.info(f"Technical analysis complete for {ticker}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_technical_agent(ticker)

    print("\n" + "="*50)
    print(f"TECHNICAL ANALYSIS: {ticker}")
    print("="*50)
    print(f"\nRating: {result['technical_rating']}")
    print(f"RSI: {result['rsi_interpretation']}")
    print(f"\n{result['summary']}\n")
    print("Key Observations:")
    for obs in result['key_observations']:
        print(f"  • {obs}")
    print("="*50)