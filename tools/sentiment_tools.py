import urllib.request
import json
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)
limiter = RateLimiter(max_calls=5, period_seconds=60)


@retry(max_attempts=3, delay=2)
def get_news_headlines(ticker: str) -> list[str]:
    """
    Fetches recent news headlines for a ticker using Yahoo Finance RSS.
    Free, no API key needed.
    """
    limiter.check()
    logger.info(f"Fetching news for {ticker}")

    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})

    with urllib.request.urlopen(req, timeout=10) as response:
        raw = response.read().decode("utf-8")

    headlines = []
    items = raw.split("<item>")[1:]
    for item in items[:10]:
        if "<title>" in item:
            start = item.index("<title>") + 7
            end = item.index("</title>")
            title = item[start:end]
            title = title.replace("<![CDATA[", "").replace("]]>", "").strip()
            headlines.append(title)

    logger.info(f"Found {len(headlines)} headlines for {ticker}")
    return headlines