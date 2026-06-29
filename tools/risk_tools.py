import yfinance as yf
import pandas as pd
import numpy as np
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)
limiter = RateLimiter(max_calls=10, period_seconds=60)


@retry(max_attempts=3, delay=2)
def get_risk_metrics(ticker: str) -> dict:
    """
    Calculates volatility, drawdown, beta, and Sharpe-like
    metrics for a ticker using 1 year of historical data.
    """
    limiter.check()
    logger.info(f"Calculating risk metrics for {ticker}")

    stock = yf.Ticker(ticker)
    df = stock.history(period="1y")

    if df.empty:
        raise ValueError(f"No data for {ticker}")

    # Daily returns
    returns = df["Close"].pct_change().dropna()

    # Annualized volatility
    volatility = round(returns.std() * np.sqrt(252) * 100, 2)

    # Max drawdown
    rolling_max = df["Close"].cummax()
    drawdown = (df["Close"] - rolling_max) / rolling_max
    max_drawdown = round(drawdown.min() * 100, 2)

    # Current drawdown from recent high
    current_drawdown = round(drawdown.iloc[-1] * 100, 2)

    # Beta vs S&P 500
    sp500 = yf.Ticker("^GSPC")
    sp500_df = sp500.history(period="1y")
    sp500_returns = sp500_df["Close"].pct_change().dropna()

    # Align dates
    aligned = pd.concat([returns, sp500_returns], axis=1).dropna()
    aligned.columns = ["stock", "market"]
    beta = round(aligned.cov().iloc[0, 1] / aligned["market"].var(), 2)

    # Sharpe ratio (simplified, assuming 4% risk free rate)
    annual_return = round(returns.mean() * 252 * 100, 2)
    sharpe = round((annual_return - 4) / volatility, 2)

    # 30-day vs 90-day volatility comparison
    vol_30d = round(returns[-30:].std() * np.sqrt(252) * 100, 2)
    vol_90d = round(returns[-90:].std() * np.sqrt(252) * 100, 2)
    vol_trend = "Increasing" if vol_30d > vol_90d else "Decreasing"

    result = {
        "ticker": ticker,
        "volatility_annual": volatility,
        "volatility_30d": vol_30d,
        "volatility_90d": vol_90d,
        "volatility_trend": vol_trend,
        "max_drawdown": max_drawdown,
        "current_drawdown": current_drawdown,
        "beta": beta,
        "annual_return": annual_return,
        "sharpe_ratio": sharpe
    }

    logger.info(f"Risk metrics calculated for {ticker}: Vol={volatility}%, Beta={beta}")
    return result