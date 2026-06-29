import yfinance as yf
import pandas as pd
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)
limiter = RateLimiter(max_calls=10, period_seconds=60)


@retry(max_attempts=3, delay=2)
def get_technical_indicators(ticker: str) -> dict:
    """
    Calculates RSI, MACD, and trend direction for a ticker
    using 90 days of historical price data.
    """
    limiter.check()
    logger.info(f"Calculating technical indicators for {ticker}")

    stock = yf.Ticker(ticker)
    df = stock.history(period="90d")

    if df.empty:
        raise ValueError(f"No historical data for {ticker}")

    # RSI (14-day)
    delta = df["Close"].diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = -delta.where(delta < 0, 0).rolling(14).mean()
    rs = gain / loss
    rsi = round(100 - (100 / (1 + rs)).iloc[-1], 2)

    # MACD (12, 26, 9)
    ema12 = df["Close"].ewm(span=12).mean()
    ema26 = df["Close"].ewm(span=26).mean()
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9).mean()
    macd_value = round(macd_line.iloc[-1], 4)
    signal_value = round(signal_line.iloc[-1], 4)
    macd_crossover = "Bullish" if macd_line.iloc[-1] > signal_line.iloc[-1] else "Bearish"

    # Trend (50-day vs 20-day SMA)
    sma20 = round(df["Close"].rolling(20).mean().iloc[-1], 2)
    sma50 = round(df["Close"].rolling(50).mean().iloc[-1], 2)
    trend = "Uptrend" if sma20 > sma50 else "Downtrend"

    # Current price vs SMAs
    current_price = round(df["Close"].iloc[-1], 2)
    above_sma20 = current_price > sma20
    above_sma50 = current_price > sma50

    result = {
        "ticker": ticker,
        "rsi": rsi,
        "macd": macd_value,
        "macd_signal": signal_value,
        "macd_crossover": macd_crossover,
        "sma20": sma20,
        "sma50": sma50,
        "trend": trend,
        "current_price": current_price,
        "above_sma20": above_sma20,
        "above_sma50": above_sma50
    }

    logger.info(f"Technical indicators calculated for {ticker}: RSI={rsi}, Trend={trend}")
    return result