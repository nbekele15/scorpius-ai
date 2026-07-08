import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.sentiment_tools import get_news_headlines
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_sentiment_agent(ticker: str) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running sentiment agent for {ticker}")

    headlines = get_news_headlines(ticker)

    if not headlines:
        logger.warning(f"No headlines found for {ticker}")
        return {
            "sentiment_score": "Neutral",
            "summary": f"No recent news headlines found for {ticker}.",
            "key_drivers": [],
            "risk_flags": []
        }

    headline_count = len(headlines)

    bullish_keywords = ["surge", "beat", "record", "growth", "profit", "gain",
                        "upgrade", "buy", "bullish", "strong", "rise", "high"]
    bearish_keywords = ["fall", "miss", "loss", "decline", "drop", "cut",
                        "downgrade", "sell", "bearish", "weak", "low", "risk",
                        "concern", "warn", "lawsuit", "investigation"]

    bull_count = sum(1 for h in headlines
                     for w in bullish_keywords if w.lower() in h.lower())
    bear_count = sum(1 for h in headlines
                     for w in bearish_keywords if w.lower() in h.lower())

    if bull_count > bear_count * 1.5:
        python_sentiment = "Bullish"
    elif bear_count > bull_count * 1.5:
        python_sentiment = "Bearish"
    else:
        python_sentiment = "Neutral"

    payload = {
        "ticker": ticker,
        "headline_count": headline_count,
        "bullish_signal_count": bull_count,
        "bearish_signal_count": bear_count,
        "python_sentiment_classification": python_sentiment,
        "headlines": headlines
    }

    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "sentiment_score": "Bullish | Neutral | Bearish",
  "summary": "2-3 sentences describing only what the headlines show",
  "key_drivers": ["driver 1", "driver 2", "driver 3"],
  "risk_flags": ["flag 1"] or []
}"""

    user_message = f"""Format this pre-calculated sentiment data into the required JSON structure.
The python_sentiment_classification field is the mathematically determined sentiment — use it as your primary signal.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    raw_text = validate_output(raw_text, context=f"sentiment_agent_{ticker}")

    try:
        result = json.loads(raw_text)
    except Exception as e:
        logger.error(f"Sentiment agent JSON parse failed for {ticker}: {e}")
        result = {
            "sentiment_score": python_sentiment,
            "summary": f"{ticker} sentiment is {python_sentiment} based on {headline_count} headlines.",
            "key_drivers": headlines[:3] if headlines else [],
            "risk_flags": []
        }

    result["sentiment_score"] = python_sentiment

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Sentiment agent complete for {ticker}: {python_sentiment}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_sentiment_agent(ticker)
    print(f"\nSentiment: {result['sentiment_score']}")
    print(f"{result['summary']}")
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.sentiment_tools import get_news_headlines
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_sentiment_agent(ticker: str) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running sentiment agent for {ticker}")

    headlines = get_news_headlines(ticker)

    if not headlines:
        logger.warning(f"No headlines found for {ticker}")
        return {
            "sentiment_score": "Neutral",
            "summary": f"No recent news headlines found for {ticker}.",
            "key_drivers": [],
            "risk_flags": []
        }

    headline_count = len(headlines)

    bullish_keywords = ["surge", "beat", "record", "growth", "profit", "gain",
                        "upgrade", "buy", "bullish", "strong", "rise", "high"]
    bearish_keywords = ["fall", "miss", "loss", "decline", "drop", "cut",
                        "downgrade", "sell", "bearish", "weak", "low", "risk",
                        "concern", "warn", "lawsuit", "investigation"]

    bull_count = sum(1 for h in headlines
                     for w in bullish_keywords if w.lower() in h.lower())
    bear_count = sum(1 for h in headlines
                     for w in bearish_keywords if w.lower() in h.lower())

    if bull_count > bear_count * 1.5:
        python_sentiment = "Bullish"
    elif bear_count > bull_count * 1.5:
        python_sentiment = "Bearish"
    else:
        python_sentiment = "Neutral"

    payload = {
        "ticker": ticker,
        "headline_count": headline_count,
        "bullish_signal_count": bull_count,
        "bearish_signal_count": bear_count,
        "python_sentiment_classification": python_sentiment,
        "headlines": headlines
    }

    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "sentiment_score": "Bullish | Neutral | Bearish",
  "summary": "2-3 sentences describing only what the headlines show",
  "key_drivers": ["driver 1", "driver 2", "driver 3"],
  "risk_flags": ["flag 1"] or []
}"""

    user_message = f"""Format this pre-calculated sentiment data into the required JSON structure.
The python_sentiment_classification field is the mathematically determined sentiment — use it as your primary signal.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    raw_text = validate_output(raw_text, context=f"sentiment_agent_{ticker}")

    try:
        result = json.loads(raw_text)
    except Exception as e:
        logger.error(f"Sentiment agent JSON parse failed for {ticker}: {e}")
        result = {
            "sentiment_score": python_sentiment,
            "summary": f"{ticker} sentiment is {python_sentiment} based on {headline_count} headlines.",
            "key_drivers": headlines[:3] if headlines else [],
            "risk_flags": []
        }

    result["sentiment_score"] = python_sentiment

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Sentiment agent complete for {ticker}: {python_sentiment}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_sentiment_agent(ticker)
    print(f"\nSentiment: {result['sentiment_score']}")
    print(f"{result['summary']}")
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.sentiment_tools import get_news_headlines
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_sentiment_agent(ticker: str) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running sentiment agent for {ticker}")

    headlines = get_news_headlines(ticker)

    if not headlines:
        logger.warning(f"No headlines found for {ticker}")
        return {
            "sentiment_score": "Neutral",
            "summary": f"No recent news headlines found for {ticker}.",
            "key_drivers": [],
            "risk_flags": []
        }

    headline_count = len(headlines)

    bullish_keywords = ["surge", "beat", "record", "growth", "profit", "gain",
                        "upgrade", "buy", "bullish", "strong", "rise", "high"]
    bearish_keywords = ["fall", "miss", "loss", "decline", "drop", "cut",
                        "downgrade", "sell", "bearish", "weak", "low", "risk",
                        "concern", "warn", "lawsuit", "investigation"]

    bull_count = sum(1 for h in headlines
                     for w in bullish_keywords if w.lower() in h.lower())
    bear_count = sum(1 for h in headlines
                     for w in bearish_keywords if w.lower() in h.lower())

    if bull_count > bear_count * 1.5:
        python_sentiment = "Bullish"
    elif bear_count > bull_count * 1.5:
        python_sentiment = "Bearish"
    else:
        python_sentiment = "Neutral"

    payload = {
        "ticker": ticker,
        "headline_count": headline_count,
        "bullish_signal_count": bull_count,
        "bearish_signal_count": bear_count,
        "python_sentiment_classification": python_sentiment,
        "headlines": headlines
    }

    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "sentiment_score": "Bullish | Neutral | Bearish",
  "summary": "2-3 sentences describing only what the headlines show",
  "key_drivers": ["driver 1", "driver 2", "driver 3"],
  "risk_flags": ["flag 1"] or []
}"""

    user_message = f"""Format this pre-calculated sentiment data into the required JSON structure.
The python_sentiment_classification field is the mathematically determined sentiment — use it as your primary signal.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    raw_text = validate_output(raw_text, context=f"sentiment_agent_{ticker}")

    try:
        result = json.loads(raw_text)
    except Exception as e:
        logger.error(f"Sentiment agent JSON parse failed for {ticker}: {e}")
        result = {
            "sentiment_score": python_sentiment,
            "summary": f"{ticker} sentiment is {python_sentiment} based on {headline_count} headlines.",
            "key_drivers": headlines[:3] if headlines else [],
            "risk_flags": []
        }

    result["sentiment_score"] = python_sentiment

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Sentiment agent complete for {ticker}: {python_sentiment}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_sentiment_agent(ticker)
    print(f"\nSentiment: {result['sentiment_score']}")
    print(f"{result['summary']}")