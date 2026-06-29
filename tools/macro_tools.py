import yfinance as yf
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)
limiter = RateLimiter(max_calls=10, period_seconds=60)


@retry(max_attempts=3, delay=2)
def get_macro_data() -> dict:
    """
    Fetches macro indicators using yfinance.
    Treasury yields, VIX, S&P 500, and DXY (dollar index).
    All free, no API key needed.
    """
    limiter.check()
    logger.info("Fetching macro data")

    # 10-year treasury yield
    tnx = yf.Ticker("^TNX")
    yield_10y = round(tnx.fast_info["last_price"] / 10, 3)

    # 2-year treasury yield
    twoyr = yf.Ticker("^IRX")
    yield_2y = round(twoyr.fast_info["last_price"] / 10, 3)

    # VIX (fear index)
    vix = yf.Ticker("^VIX")
    vix_value = round(vix.fast_info["last_price"], 2)

    # S&P 500
    sp500 = yf.Ticker("^GSPC")
    sp500_price = round(sp500.fast_info["last_price"], 2)
    sp500_hist = sp500.history(period="5d")
    sp500_change = round(
        ((sp500_hist["Close"].iloc[-1] - sp500_hist["Close"].iloc[0])
        / sp500_hist["Close"].iloc[0]) * 100, 2
    )

    # Dollar index
    dxy = yf.Ticker("DX-Y.NYB")
    dxy_value = round(dxy.fast_info["last_price"], 2)

    result = {
        "yield_10y": yield_10y,
        "yield_2y": yield_2y,
        "yield_curve": round(yield_10y - yield_2y, 3),
        "vix": vix_value,
        "vix_environment": "High Fear" if vix_value > 25 else "Elevated" if vix_value > 18 else "Low Fear",
        "sp500": sp500_price,
        "sp500_5d_change": sp500_change,
        "dxy": dxy_value
    }

    logger.info(f"Macro data fetched: VIX={vix_value}, 10Y={yield_10y}%")
    return result