import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.sentiment_tools import get_news_headlines
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_sentiment_agent(ticker: str) -> dict:
    """
    Fetches news headlines for a ticker and uses Claude
    to analyze the sentiment.
    """
    ticker = validate_ticker(ticker)
    logger.info(f"Running sentiment agent for {ticker}")

    # Step 1: fetch headlines
    headlines = get_news_headlines(ticker)

    if not headlines:
        logger.warning(f"No headlines found for {ticker}")
        return {"error": "No headlines found"}

    # Step 2: load prompt
    with open("prompts/sentiment_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: send to Claude
    headlines_text = "\n".join([f"- {h}" for h in headlines])
    user_message = f"""Here are the latest news headlines for {ticker}:

{headlines_text}

Analyze the sentiment and respond in the JSON format specified."""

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
        data_used={"headlines": headlines},
        analysis=json.dumps(result)
    )

    logger.info(f"Sentiment analysis complete for {ticker}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_sentiment_agent(ticker)

    print("\n" + "="*50)
    print(f"SENTIMENT ANALYSIS: {result.get('ticker', ticker)}")
    print("="*50)
    print(f"\nSentiment: {result['sentiment_score']}")
    print(f"\n{result['summary']}\n")
    print("Key Drivers:")
    for driver in result['key_drivers']:
        print(f"  • {driver}")
    if result['risk_flags']:
        print("\nRisk Flags:")
        for flag in result['risk_flags']:
            print(f"  ⚠️  {flag}")
    print("="*50)