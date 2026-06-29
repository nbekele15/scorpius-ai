import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.risk_tools import get_risk_metrics
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_risk_agent(ticker: str) -> dict:
    """
    Calculates risk metrics for a ticker and uses Claude
    to interpret them in plain english.
    """
    ticker = validate_ticker(ticker)
    logger.info(f"Running risk agent for {ticker}")

    # Step 1: calculate risk metrics
    risk_data = get_risk_metrics(ticker)

    # Step 2: load prompt
    with open("prompts/risk_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: send to Claude
    user_message = f"""Here are the risk metrics for {ticker}:

Annual Volatility: {risk_data['volatility_annual']}%
30-Day Volatility: {risk_data['volatility_30d']}%
90-Day Volatility: {risk_data['volatility_90d']}%
Volatility Trend: {risk_data['volatility_trend']}
Max Drawdown (1 year): {risk_data['max_drawdown']}%
Current Drawdown from High: {risk_data['current_drawdown']}%
Beta vs S&P 500: {risk_data['beta']}
Annual Return: {risk_data['annual_return']}%
Sharpe Ratio: {risk_data['sharpe_ratio']}

Analyze the risk profile and respond in the JSON format specified."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    result = json.loads(raw_text)

    # Step 4: audit log
    log_analysis(
        ticker=ticker,
        data_used=risk_data,
        analysis=json.dumps(result)
    )

    logger.info(f"Risk analysis complete for {ticker}: {result['risk_rating']}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_risk_agent(ticker)

    print("\n" + "="*50)
    print(f"RISK ANALYSIS: {ticker}")
    print("="*50)
    print(f"\nRisk Rating: {result['risk_rating']}")
    print(f"\n{result['summary']}\n")
    print("Key Observations:")
    for obs in result['key_observations']:
        print(f"  • {obs}")
    if result['risk_flags']:
        print("\nRisk Flags:")
        for flag in result['risk_flags']:
            print(f"  ⚠️  {flag}")
    print("="*50)