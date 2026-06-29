import yfinance as yf
from models import StockData
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)

# Yahoo Finance is lenient, but we'll be respectful anyway
limiter = RateLimiter(max_calls=10, period_seconds=60)


@retry(max_attempts=3, delay=2)
def get_stock_data(ticker: str) -> StockData:
    """
    Fetches current price, volume, and 52-week range for a ticker.
    Returns a validated StockData object.
    """
    limiter.check()

    logger.info(f"Fetching market data for {ticker}")

    stock = yf.Ticker(ticker)
    info = stock.info

    if not info or "currentPrice" not in info:
        raise ValueError(f"No data returned for ticker: {ticker}")

    data = StockData(
        ticker=ticker,
        price=info.get("currentPrice"),
        volume=info.get("volume"),
        fifty_two_week_high=info.get("fiftyTwoWeekHigh"),
        fifty_two_week_low=info.get("fiftyTwoWeekLow"),
        market_cap=info.get("marketCap"),
    )

    logger.info(f"Successfully fetched data for {ticker}: ${data.price}")
    return data