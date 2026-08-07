import yfinance as yf
from datetime import datetime, date
import numpy as np
import pandas as pd
from utils.logger import get_logger
from utils.error_handler import retry
from utils.rate_limiter import RateLimiter

logger = get_logger(__name__)
limiter = RateLimiter(max_calls=10, period_seconds=60)


def fetch_best_history(stock, ticker: str):
    """
    Tries multiple periods to get the best available price history.
    Returns (df, period_used, data_quality)
    """
    periods = [
        ("1y",  "Full — 1 year"),
        ("6mo", "Partial — 6 months"),
        ("3mo", "Partial — 3 months"),
        ("1mo", "Limited — 1 month"),
        ("max", "Maximum available"),
    ]

    for period, label in periods:
        try:
            df = stock.history(period=period)
            if not df.empty and len(df) >= 10:
                logger.info(f"Got {len(df)} days of history for {ticker} ({label})")
                return df, period, label
        except Exception as e:
            logger.warning(f"Failed to get {period} history for {ticker}: {e}")
            continue

    return pd.DataFrame(), "none", "No price history available"


def fetch_implied_volatility(stock, ticker: str) -> float:
    """
    Tries to get implied volatility from the options chain.
    More reliable than historical vol for newly listed stocks.
    """
    try:
        expirations = stock.options
        if not expirations:
            return None

        chain = stock.option_chain(expirations[0])
        calls = chain.calls
        puts = chain.puts

        if not calls.empty and "impliedVolatility" in calls.columns:
            iv = calls["impliedVolatility"].median()
            if iv and iv > 0:
                return round(float(iv) * 100, 2)

        if not puts.empty and "impliedVolatility" in puts.columns:
            iv = puts["impliedVolatility"].median()
            if iv and iv > 0:
                return round(float(iv) * 100, 2)

    except Exception as e:
        logger.warning(f"Could not fetch IV for {ticker}: {e}")

    return None


def fetch_current_price(stock, df) -> float:
    """
    Tries multiple methods to get current price.
    """
    if not df.empty:
        price = df["Close"].iloc[-1]
        if price and price > 0:
            return round(float(price), 2)

    try:
        price = stock.fast_info.get("last_price")
        if price and price > 0:
            return round(float(price), 2)
    except:
        pass

    try:
        info = stock.info
        for key in ["currentPrice", "regularMarketPrice", "previousClose", "navPrice"]:
            price = info.get(key)
            if price and float(price) > 0:
                return round(float(price), 2)
    except:
        pass

    return None


@retry(max_attempts=3, delay=2)
def get_options_context(ticker: str, strike: float, days_to_exp: int, direction: str) -> dict:
    """
    Calculates historical probability and context for an options trade.
    Always returns something useful even with limited data.
    """
    limiter.check()
    logger.info(f"Calculating options context for {ticker} ${strike} {direction} {days_to_exp}d")

    stock = yf.Ticker(ticker)
    df, period_used, data_quality = fetch_best_history(stock, ticker)
    current_price = fetch_current_price(stock, df)
    implied_vol = fetch_implied_volatility(stock, ticker)

    if not current_price or current_price == 0:
        current_price = strike
        logger.warning(f"No price data for {ticker}, using strike as reference")

    # IPO / first-trade reference — pure Python
    first_trade_price = None
    pct_from_first_trade = None
    trading_days_available = 0

    if not df.empty:
        try:
            first_trade_price = round(float(df["Close"].iloc[0]), 2)
            trading_days_available = len(df)
            if first_trade_price and first_trade_price > 0:
                pct_from_first_trade = round(
                    (current_price - first_trade_price) / first_trade_price * 100, 2
                )
        except Exception:
            pass
    
    required_move = round(strike - current_price, 2)
    required_move_pct = round((required_move / current_price) * 100, 2) if current_price else 0

    hit_count = 0
    total_windows = 0
    avg_move = 0.0
    max_move = 0.0
    historical_probability = 0.0

    if not df.empty and len(df) >= days_to_exp + 5:
        closes = df["Close"]
        all_moves = []

        for i in range(len(closes) - days_to_exp):
            start_price = closes.iloc[i]
            end_price = closes.iloc[i + days_to_exp]
            if start_price == 0:
                continue
            move_pct = ((end_price - start_price) / start_price) * 100
            total_windows += 1
            all_moves.append(abs(move_pct))

            if direction.lower() == "put":
                if move_pct <= required_move_pct:
                    hit_count += 1
            elif direction.lower() == "call":
                if move_pct >= required_move_pct:
                    hit_count += 1

        if total_windows > 0:
            historical_probability = round((hit_count / total_windows) * 100, 1)
        if all_moves:
            avg_move = round(np.mean(all_moves), 2)
            max_move = round(np.max(all_moves), 2)

    vol_30d = 0.0
    vol_90d = 0.0
    expected_move_pct = 0.0

    if not df.empty and len(df) >= 5:
        returns = df["Close"].pct_change().dropna()

        if len(returns) >= 30:
            vol_30d = round(returns[-30:].std() * np.sqrt(252) * 100, 2)
        elif len(returns) >= 5:
            vol_30d = round(returns.std() * np.sqrt(252) * 100, 2)

        if len(returns) >= 90:
            vol_90d = round(returns[-90:].std() * np.sqrt(252) * 100, 2)
        else:
            vol_90d = vol_30d

        daily_vol = returns.std() if len(returns) > 0 else 0
        expected_move_pct = round(daily_vol * np.sqrt(days_to_exp) * 100, 2)

    if vol_30d == 0 and implied_vol:
        vol_30d = implied_vol
        vol_90d = implied_vol
        daily_iv = implied_vol / 100 / np.sqrt(252)
        expected_move_pct = round(daily_iv * np.sqrt(days_to_exp) * 100, 2)
        logger.info(f"Using implied volatility ({implied_vol}%) as fallback for {ticker}")

    if total_windows >= 200:
        data_confidence = "High — full year of data"
    elif total_windows >= 60:
        data_confidence = "Medium — partial history available"
    elif total_windows >= 10:
        data_confidence = "Low — limited price history"
    elif implied_vol:
        data_confidence = "Implied Vol Only — no price history, using options chain IV"
    else:
        data_confidence = "Insufficient — newly listed or no market data"

    result = {
        "ticker": ticker,
        "current_price": current_price,
        "strike": strike,
        "direction": direction,
        "days_to_exp": days_to_exp,
        "required_move_dollars": required_move,
        "required_move_pct": required_move_pct,
        "historical_probability": historical_probability,
        "hit_count": hit_count,
        "total_windows": total_windows,
        "vol_30d": vol_30d,
        "vol_90d": vol_90d,
        "expected_move_pct": expected_move_pct,
        "avg_historical_move_pct": avg_move,
        "max_historical_move_pct": max_move,
        "implied_vol": implied_vol or 0.0,
        "data_quality": data_quality,
        "data_confidence": data_confidence,
        "period_used": period_used,
        "first_trade_price": first_trade_price,
        "pct_from_first_trade": pct_from_first_trade,
        "trading_days_available": trading_days_available,
    }

    logger.info(f"Options context complete for {ticker}: {data_confidence}, prob={historical_probability}%")
    return result


def get_alternative_scenarios(ticker: str, strike: float, days_to_exp: int, direction: str, current_probability: float = 0, current_required_move_pct: float = 0) -> list:
    """
    Tests nearby strikes and expiration dates to find better setups.
    Returns ranked alternatives with historical probability and edge ratio.
    Pure research — shows what the data says about similar contracts.
    """
    logger.info(f"Generating alternative scenarios for {ticker} ${strike} {direction} {days_to_exp}d")

    stock = yf.Ticker(ticker)
    df, _, _ = fetch_best_history(stock, ticker)

    if df.empty or len(df) < 30:
        implied_vol = fetch_implied_volatility(stock, ticker)
        return get_iv_only_alternatives(ticker, strike, days_to_exp, direction, implied_vol or 0)

    current_price = fetch_current_price(stock, df)
    if not current_price:
        return []

    returns = df["Close"].pct_change().dropna()
    daily_vol = returns.std()
    closes = df["Close"]

    def calculate_scenario(alt_strike, alt_days):
        """Calculate stats for a given strike + expiry combination."""
        required_move = alt_strike - current_price
        required_move_pct = round((required_move / current_price) * 100, 2)

        if abs(required_move_pct) < 0.1:
            return None  # Skip strikes too close to current price

        hit_count = 0
        total_windows = 0

        for i in range(len(closes) - alt_days):
            if i + alt_days >= len(closes):
                break
            start = closes.iloc[i]
            end = closes.iloc[i + alt_days]
            if start == 0:
                continue
            move_pct = ((end - start) / start) * 100
            total_windows += 1
            if direction.lower() == "put":
                if move_pct <= required_move_pct:
                    hit_count += 1
            else:
                if move_pct >= required_move_pct:
                    hit_count += 1

        # Minimum sample size — don't trust less than 20 windows
        if total_windows < 20:
            return None

        hist_prob = round((hit_count / total_windows) * 100, 1)

        # Use correct daily_vol for THIS expiration period
        expected_move = round(daily_vol * np.sqrt(alt_days) * 100, 2)
        edge_ratio = round(expected_move / abs(required_move_pct), 2) if required_move_pct != 0 else 0

        if edge_ratio >= 3.0:
            edge_rating = "Exceptional"
        elif edge_ratio >= 2.0:
            edge_rating = "Strong"
        elif edge_ratio >= 1.0:
            edge_rating = "Moderate"
        else:
            edge_rating = "Weak"

        # Combined score — weights both probability and edge
        score = round(hist_prob * edge_ratio, 2)

        return {
            "strike": alt_strike,
            "days": alt_days,
            "required_move_pct": required_move_pct,
            "historical_probability": hist_prob,
            "hit_count": hit_count,
            "total_windows": total_windows,
            "edge_ratio": edge_ratio,
            "edge_rating": edge_rating,
            "score": score,
            "best": False
        }

    # Generate strikes — finer granularity, 8 points instead of 5
    strike_pcts = [-1.0, -2.0, -3.5, -5.0, -7.0, -10.0, -13.0, -15.0] if direction.lower() == "put" \
        else [1.0, 2.0, 3.5, 5.0, 7.0, 10.0, 13.0, 15.0]

    alternative_strikes = []
    for pct in strike_pcts:
        alt = round(current_price * (1 + pct / 100), 2)
        if alt != strike and alt > 0:
            alternative_strikes.append(alt)

    # Generate expirations
    alternative_days = [d for d in [7, 10, 14, 21, 30] if d != days_to_exp]

    scenarios = []

    # Test all strikes at original expiry
    for alt_strike in alternative_strikes:
        result = calculate_scenario(alt_strike, days_to_exp)
        if result:
            scenarios.append(result)

    # Test top 3 strikes at alternative expirations
    if scenarios:
        top_strikes = sorted(scenarios, key=lambda x: x["score"], reverse=True)[:3]
        for s in top_strikes:
            for alt_days in alternative_days[:3]:
                result = calculate_scenario(s["strike"], alt_days)
                if result:
                    # Avoid duplicates
                    exists = any(x["strike"] == result["strike"] and x["days"] == result["days"] for x in scenarios)
                    if not exists:
                        scenarios.append(result)

    # Current setup score — use passed parameters (fixes the silent bug)
    current_expected = round(daily_vol * np.sqrt(days_to_exp) * 100, 2)
    current_edge = round(current_expected / abs(current_required_move_pct), 2) if current_required_move_pct != 0 else 0
    current_score = round(current_probability * current_edge, 2)

   # Always return the 3 strongest alternatives regardless of current setup
    scenarios.sort(key=lambda x: x["score"], reverse=True)

    if not scenarios:
        return []

    scenarios[0]["best"] = True
    for s in scenarios[1:]:
        s["best"] = False

    return scenarios[:3]

def get_iv_only_alternatives(ticker: str, strike: float, days_to_exp: int, direction: str, implied_vol: float) -> list:
    """
    Generates alternative scenarios using IV math only.
    Used when there is insufficient price history.
    """
    if not implied_vol or implied_vol == 0:
        return []

    logger.info(f"Generating IV-only alternatives for {ticker}")

    stock = yf.Ticker(ticker)
    current_price = None

    try:
        df, _, _ = fetch_best_history(stock, ticker)
        current_price = fetch_current_price(stock, df)
    except:
        pass

    if not current_price:
        return []

    daily_iv = implied_vol / 100 / np.sqrt(252)
    scenarios = []

    strike_pcts = [-1.0, -2.0, -3.5, -5.0, -7.0, -10.0, -13.0, -15.0] if direction.lower() == "put" \
        else [1.0, 2.0, 3.5, 5.0, 7.0, 10.0, 13.0, 15.0]

    alternative_days = [d for d in [7, 10, 14, 21, 30] if d != days_to_exp]

    for pct in strike_pcts:
        alt_strike = round(current_price * (1 + pct / 100), 2)
        if alt_strike == strike or alt_strike <= 0:
            continue

        required_move = alt_strike - current_price
        required_move_pct = round((required_move / current_price) * 100, 2)

        if abs(required_move_pct) < 0.1:
            continue

        expected_move = round(daily_iv * np.sqrt(days_to_exp) * 100, 2)
        edge_ratio = round(expected_move / abs(required_move_pct), 2) if required_move_pct != 0 else 0

        if edge_ratio >= 3.0:
            edge_rating = "Exceptional"
        elif edge_ratio >= 2.0:
            edge_rating = "Strong"
        elif edge_ratio >= 1.0:
            edge_rating = "Moderate"
        else:
            edge_rating = "Weak"

        scenarios.append({
            "strike": alt_strike,
            "days": days_to_exp,
            "required_move_pct": required_move_pct,
            "historical_probability": None,
            "hit_count": 0,
            "total_windows": 0,
            "edge_ratio": edge_ratio,
            "edge_rating": edge_rating,
            "score": round(edge_ratio * 100, 2),
            "best": False,
            "iv_only": True
        })

    closest_strike = round(current_price * (1 + strike_pcts[1] / 100), 2)
    for alt_days in alternative_days[:3]:
        required_move = closest_strike - current_price
        required_move_pct = round((required_move / current_price) * 100, 2)

        if abs(required_move_pct) < 0.1:
            continue

        expected_move = round(daily_iv * np.sqrt(alt_days) * 100, 2)
        edge_ratio = round(expected_move / abs(required_move_pct), 2) if required_move_pct != 0 else 0

        if edge_ratio >= 3.0:
            edge_rating = "Exceptional"
        elif edge_ratio >= 2.0:
            edge_rating = "Strong"
        elif edge_ratio >= 1.0:
            edge_rating = "Moderate"
        else:
            edge_rating = "Weak"

        exists = any(x["strike"] == closest_strike and x["days"] == alt_days for x in scenarios)
        if not exists:
            scenarios.append({
                "strike": closest_strike,
                "days": alt_days,
                "required_move_pct": required_move_pct,
                "historical_probability": None,
                "hit_count": 0,
                "total_windows": 0,
                "edge_ratio": edge_ratio,
                "edge_rating": edge_rating,
                "score": round(edge_ratio * 100, 2),
                "best": False,
                "iv_only": True
            })

    scenarios.sort(key=lambda x: x["score"], reverse=True)

    if not scenarios:
        return []

    scenarios[0]["best"] = True
    return scenarios[:3]

def get_opposite_direction_context(ticker: str, strike: float, days_to_exp: int, direction: str) -> list:
    """
    Calculates equivalent scenarios for the opposite directional thesis.
    Pure Python math — no LLM involved.
    Labeled clearly as reference data only, not a suggestion to switch.
    """
    logger.info(f"Calculating opposite direction context for {ticker}")

    opposite = "call" if direction.lower() == "put" else "put"

    stock = yf.Ticker(ticker)
    df, _, _ = fetch_best_history(stock, ticker)

    if df.empty or len(df) < 30:
        implied_vol = fetch_implied_volatility(stock, ticker)
        if not implied_vol:
            return []
        current_price = fetch_current_price(stock, df)
        if not current_price:
            return []
        return get_iv_only_alternatives(ticker, strike, days_to_exp, opposite, implied_vol)

    current_price = fetch_current_price(stock, df)
    if not current_price:
        return []

    returns = df["Close"].pct_change().dropna()
    daily_vol = returns.std()
    closes = df["Close"]

    # Mirror the original strike distance but in opposite direction
    original_distance_pct = abs((strike - current_price) / current_price * 100)

    # Generate equivalent strikes in opposite direction
    if opposite == "call":
        strike_pcts = [
            original_distance_pct * 0.5,
            original_distance_pct,
            original_distance_pct * 1.5,
            original_distance_pct * 2.0
        ]
    else:
        strike_pcts = [
            -original_distance_pct * 0.5,
            -original_distance_pct,
            -original_distance_pct * 1.5,
            -original_distance_pct * 2.0
        ]

    scenarios = []

    for pct in strike_pcts:
        alt_strike = round(current_price * (1 + pct / 100), 2)
        if alt_strike <= 0:
            continue

        required_move = alt_strike - current_price
        required_move_pct = round((required_move / current_price) * 100, 2)

        if abs(required_move_pct) < 0.1:
            continue

        hit_count = 0
        total_windows = 0

        for i in range(len(closes) - days_to_exp):
            if i + days_to_exp >= len(closes):
                break
            start = closes.iloc[i]
            end = closes.iloc[i + days_to_exp]
            if start == 0:
                continue
            move_pct = ((end - start) / start) * 100
            total_windows += 1

            if opposite == "call":
                if move_pct >= required_move_pct:
                    hit_count += 1
            else:
                if move_pct <= required_move_pct:
                    hit_count += 1

        if total_windows < 20:
            continue

        hist_prob = round((hit_count / total_windows) * 100, 1)
        expected_move = round(daily_vol * np.sqrt(days_to_exp) * 100, 2)
        edge_ratio = round(expected_move / abs(required_move_pct), 2) if required_move_pct != 0 else 0

        if edge_ratio >= 3.0:
            edge_rating = "Exceptional"
        elif edge_ratio >= 2.0:
            edge_rating = "Strong"
        elif edge_ratio >= 1.0:
            edge_rating = "Moderate"
        else:
            edge_rating = "Weak"

        scenarios.append({
            "strike": alt_strike,
            "days": days_to_exp,
            "direction": opposite,
            "required_move_pct": required_move_pct,
            "historical_probability": hist_prob,
            "edge_ratio": edge_ratio,
            "edge_rating": edge_rating,
            "score": round(hist_prob * edge_ratio, 2)
        })

    scenarios.sort(key=lambda x: x["score"], reverse=True)
    return scenarios[:3]

def get_option_premium(ticker: str, strike: float, days_to_exp: int, direction: str) -> dict:
    """
    Pulls real bid/ask/last premium for a specific contract from the options chain.
    Finds the expiration closest to days_to_exp and the strike closest to requested.
    Pure Python — no LLM.
    """
    clean_direction = direction.strip().lower()
    logger.info(f"Fetching premium for {ticker} ${strike} {clean_direction} {days_to_exp}d")

    result = {
        "premium_available": False,
        "bid": None,
        "ask": None,
        "last_price": None,
        "mid_price": None,
        "actual_strike": None,
        "actual_expiration": None,
        "actual_days_to_exp": None,
        "open_interest": None,
        "volume": None,
        "contract_iv": None
    }

    try:
        stock = yf.Ticker(ticker)
        expirations = stock.options
        if not expirations:
            logger.warning(f"No expirations available for {ticker}")
            return result

        today = date.today()
        best_exp = None
        best_diff = None

        for exp in expirations:
            try:
                exp_date = datetime.strptime(exp, "%Y-%m-%d").date()
                diff = abs((exp_date - today).days - days_to_exp)
                if best_diff is None or diff < best_diff:
                    best_diff = diff
                    best_exp = exp
            except Exception:
                continue

        if not best_exp:
            return result

        exp_date = datetime.strptime(best_exp, "%Y-%m-%d").date()
        actual_days = (exp_date - today).days

        chain = stock.option_chain(best_exp)
        df = chain.puts if clean_direction == "put" else chain.calls

        if df is None or df.empty:
            logger.warning(f"Empty {clean_direction} chain for {ticker} {best_exp}")
            return result

        df = df.copy()
        df["strike_diff"] = (df["strike"] - strike).abs()
        row = df.sort_values("strike_diff").iloc[0]

        def safe_num(val):
            try:
                f = float(val)
                return round(f, 4) if f == f else None
            except Exception:
                return None

        bid = safe_num(row.get("bid"))
        ask = safe_num(row.get("ask"))
        last = safe_num(row.get("lastPrice"))
        iv_val = safe_num(row.get("impliedVolatility"))

        mid = None
        if bid is not None and ask is not None and bid > 0 and ask > 0:
            mid = round((bid + ask) / 2, 2)
        elif last is not None and last > 0:
            mid = round(last, 2)

        result.update({
            "premium_available": mid is not None,
            "bid": bid,
            "ask": ask,
            "last_price": last,
            "mid_price": mid,
            "actual_strike": safe_num(row.get("strike")),
            "actual_expiration": best_exp,
            "actual_days_to_exp": actual_days,
            "open_interest": safe_num(row.get("openInterest")),
            "volume": safe_num(row.get("volume")),
            "contract_iv": round(iv_val * 100, 2) if iv_val is not None else None
        })

        logger.info(f"Premium found for {ticker}: strike ${result['actual_strike']}, mid ${mid}, exp {best_exp}")

    except Exception as e:
        logger.warning(f"Could not fetch premium for {ticker}: {e}")

    return result

def get_sell_side_context(ticker: str, strike: float, days_to_exp: int, direction: str) -> dict:
    """
    Calculates context for SELLING an option (short put / short call).
    Seller profits when price does NOT reach the strike.
    Pure Python — no LLM.
    """
    clean_direction = direction.strip().lower()
    logger.info(f"Calculating sell-side context for {ticker} ${strike} short {clean_direction} {days_to_exp}d")

    base = get_options_context(ticker, strike, days_to_exp, clean_direction)
    premium = get_option_premium(ticker, strike, days_to_exp, clean_direction)

    hit_prob = base.get("historical_probability") or 0
    expected = base.get("expected_move_pct") or 0
    required = abs(base.get("required_move_pct") or 0)
    total_windows = base.get("total_windows", 0)

# Cap at 99.9 — never present a probability as a certainty
    keep_premium_prob = min(99.9, round(100 - hit_prob, 1)) if total_windows > 0 else None    
    safety_ratio = round(required / expected, 2) if expected != 0 else None

    if safety_ratio is None:
        safety_rating = "Unknown (No Data)"
    elif safety_ratio >= 2.5:
        safety_rating = "Deep Buffer"
    elif safety_ratio >= 1.5:
        safety_rating = "Comfortable Buffer"
    elif safety_ratio >= 1.0:
        safety_rating = "Thin Buffer"
    else:
        safety_rating = "Inside Expected Move"

    if total_windows == 0:
        assignment_risk = "Unknown (No Data)"
    elif hit_prob >= 40:
        assignment_risk = "High"
    elif hit_prob >= 20:
        assignment_risk = "Moderate"
    elif hit_prob >= 5:
        assignment_risk = "Low"
    else:
        assignment_risk = "Minimal"

    mid = premium.get("mid_price")
    credit_per_contract = round(mid * 100, 2) if mid else None

    if clean_direction == "call":
        loss_profile = "Undefined — a naked short call has no capped upside loss"
        breakeven = round(strike + mid, 2) if mid else None
    else:
        max_loss = round(strike * 100, 2)
        loss_profile = f"Defined — maximum loss if price goes to zero is ${max_loss} per contract less premium received"
        breakeven = round(strike - mid, 2) if mid else None

    result = dict(base)
    result.update({
        "position_type": f"short_{clean_direction}",
        "assignment_probability": hit_prob,
        "expire_worthless_probability": keep_premium_prob,
        "safety_ratio": safety_ratio,
        "safety_rating": safety_rating,
        "assignment_risk": assignment_risk,
        "loss_profile": loss_profile,
        "credit_received": credit_per_contract,
        "breakeven_price": breakeven,
        "premium_data": premium,
        "breakeven_note": f"Strike sits {required}% away versus a {expected}% expected move over {days_to_exp} days"
    })

    logger.info(f"Sell-side context complete for {ticker}: {safety_rating}, assignment risk {assignment_risk}")
    return result