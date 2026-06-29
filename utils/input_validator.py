import re
from utils.logger import get_logger

logger = get_logger(__name__)


def validate_ticker(ticker: str) -> str:
    """
    Makes sure a ticker symbol is safe and properly formatted
    before it's used anywhere in the system.
    """
    if not ticker:
        raise ValueError("Ticker cannot be empty")

    ticker = ticker.strip().upper()

    # Tickers are 1-5 uppercase letters (allow . and - for some tickers)
    if not re.match(r"^[A-Z.\-]{1,6}$", ticker):
        logger.error(f"Invalid ticker format: {ticker}")
        raise ValueError(f"Invalid ticker format: {ticker}")

    return ticker