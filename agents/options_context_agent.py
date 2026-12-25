import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from tools.options_tools import get_options_context, get_alternative_scenarios, get_opposite_direction_context, get_sell_side_context
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import build_payload
from utils.claude_json import call_claude_json

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

_SIGNAL = {
    "type": "object",
    "properties": {"aligned": {"type": "boolean"}, "note": {"type": "string"}},
    "required": ["aligned", "note"],
    "additionalProperties": False,
}
_SIGNAL_KEYS = ["sentiment", "technical", "macro", "risk", "rsi"]
SCHEMA = {
    "type": "object",
    "properties": {
        "bottom_line": {"type": "string"},
        "signal_breakdown": {
            "type": "object",
            "properties": {k: _SIGNAL for k in _SIGNAL_KEYS},
            "required": _SIGNAL_KEYS,
            "additionalProperties": False,
        },
    },
    "required": ["bottom_line", "signal_breakdown"],
    "additionalProperties": False,
}


def run_options_agent(ticker: str, strike: float, days_to_exp: int, direction: str, other_agents: dict = None, action: str = "buy") -> dict:
    ticker = validate_ticker(ticker)
    action = (action or "buy").strip().lower()
    is_sell = action == "sell"
    logger.info(f"Running options agent for {ticker} ${strike} {action} {direction} {days_to_exp}d")

    # Step 1: get options data — buy or sell side
    if is_sell:
        options_data = get_sell_side_context(ticker, strike, days_to_exp, direction)
    else:
        options_data = get_options_context(ticker, strike, days_to_exp, direction)

    # Step 2: get alternative scenarios
    alternatives = get_alternative_scenarios(
        ticker, strike, days_to_exp, direction,
        current_probability=options_data["historical_probability"],
        current_required_move_pct=options_data["required_move_pct"]
    )

    # Step 3: Python calculates ALL scores deterministically
    is_put = direction.lower() == "put"
    is_call = direction.lower() == "call"

    sentiment_score = other_agents.get("sentiment", {}).get("sentiment_score", "") if other_agents else ""
    technical_rating = other_agents.get("technical", {}).get("technical_rating", "") if other_agents else ""
    macro_env = other_agents.get("macro", {}).get("macro_environment", "") if other_agents else ""
    risk_rating = other_agents.get("risk", {}).get("risk_rating", "") if other_agents else ""
    rsi_val = other_agents.get("technical", {}).get("rsi_value", 50) if other_agents else 50
    rsi_interp = other_agents.get("technical", {}).get("rsi_interpretation", "") if other_agents else ""

    signal_count = 0

    # For a SELLER the winning condition inverts:
    # short put profits when price does NOT fall, short call when it does NOT rise.
    if is_sell:
        wants_bearish = is_call
        wants_bullish = is_put
    else:
        wants_bearish = is_put
        wants_bullish = is_call

    stance = "short" if is_sell else "long"
    position_label = f"{stance} {direction.lower()}"

    if (wants_bearish and "bear" in sentiment_score.lower()) or (wants_bullish and "bull" in sentiment_score.lower()):
        signal_count += 1
        sentiment_aligned = True
        sentiment_note = f"{sentiment_score} sentiment supports the {position_label} position"
    else:
        sentiment_aligned = False
        sentiment_note = f"{sentiment_score} sentiment does not support the {position_label} position"

    if (wants_bearish and "bear" in technical_rating.lower()) or (wants_bullish and "bull" in technical_rating.lower()):
        signal_count += 1
        technical_aligned = True
        technical_note = f"{technical_rating} technicals support the {position_label} position, RSI {rsi_val} — {rsi_interp}"
    else:
        technical_aligned = False
        technical_note = f"{technical_rating} technicals do not support the {position_label} position, RSI {rsi_val} — {rsi_interp}"

    if (wants_bearish and "risk-off" in macro_env.lower()) or (wants_bullish and "risk-on" in macro_env.lower()):
        signal_count += 1
        macro_aligned = True
        macro_note = f"{macro_env} macro environment supports the {position_label} position"
    else:
        macro_aligned = False
        macro_note = f"{macro_env} macro environment does not support the {position_label} position"

    # Volatility: buyers need movement, sellers need stillness
    risk_aligned = False
    if is_sell:
        risk_note = f"{risk_rating} risk rating — volatility {options_data.get('vol_30d', 0)}% raises both premium collected and assignment odds"
    else:
        risk_note = f"{risk_rating} risk rating — volatility {options_data.get('vol_30d', 0)}% favors movement but not direction"

    try:
        rsi_num = float(rsi_val) if rsi_val else 50
        if wants_bearish and rsi_num > 65:
            signal_count += 1
            rsi_aligned = True
            rsi_note = f"RSI {rsi_num} overbought — supports the {position_label} thesis"
        elif wants_bullish and rsi_num < 35:
            signal_count += 1
            rsi_aligned = True
            rsi_note = f"RSI {rsi_num} oversold — supports the {position_label} thesis"
        elif wants_bearish and rsi_num < 35:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} oversold — bounce risk conflicts with the {position_label} thesis"
        elif wants_bullish and rsi_num > 65:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} overbought — pullback risk conflicts with the {position_label} thesis"
        else:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} neutral — no directional bias for the {position_label} position"
    except:
        rsi_aligned = False
        rsi_num = 50
        rsi_note = "RSI unavailable"

    direction_label = "Bearish" if wants_bearish else "Bullish"
    signal_score = f"{signal_count}/5 {direction_label}"

    expected = options_data.get("expected_move_pct", 0)
    required = abs(options_data.get("required_move_pct", 1))

    if is_sell:
        # Seller edge: how far the strike sits BEYOND the expected move
        edge_ratio = round(required / expected, 2) if expected != 0 else 0
        if edge_ratio >= 2.5:
            edge_rating = "Deep Buffer"
        elif edge_ratio >= 1.5:
            edge_rating = "Comfortable Buffer"
        elif edge_ratio >= 1.0:
            edge_rating = "Thin Buffer"
        else:
            edge_rating = "Inside Expected Move"
    else:
        edge_ratio = round(expected / required, 2) if required != 0 else 0
        if edge_ratio >= 3.0:
            edge_rating = "Exceptional"
        elif edge_ratio >= 2.0:
            edge_rating = "Strong"
        elif edge_ratio >= 1.0:
            edge_rating = "Moderate"
        else:
            edge_rating = "Weak"

    # Key conflict — Python identifies
    conflicts = []
    if wants_bearish and rsi_num < 35:
        conflicts.append(f"RSI {rsi_num} oversold creates bounce risk opposing the {position_label} thesis")
    if wants_bullish and rsi_num > 65:
        conflicts.append(f"RSI {rsi_num} overbought creates pullback risk opposing the {position_label} thesis")
    if wants_bearish and "risk-on" in macro_env.lower():
        conflicts.append(f"Risk-On macro environment opposes the {position_label} thesis")
    if wants_bullish and "risk-off" in macro_env.lower():
        conflicts.append(f"Risk-Off macro environment opposes the {position_label} thesis")

    if is_sell:
        if edge_ratio < 1.0:
            conflicts.append(f"Strike sits {required}% away, inside the {expected}% expected move — elevated assignment exposure")
        if options_data.get("assignment_risk") == "High":
            conflicts.append(f"Assignment probability of {options_data.get('assignment_probability')}% is elevated")
        if direction.lower() == "call":
            conflicts.append("Short call carries undefined upside loss exposure")
    else:
        if edge_ratio < 1.0:
            conflicts.append(f"Required move {required}% exceeds expected move {expected}% — unfavorable edge")

    key_conflict = conflicts[0] if conflicts else "None"

    # Theta decay — works FOR the seller, AGAINST the buyer
    if is_sell:
        if days_to_exp <= 7:
            theta_note = f"{days_to_exp} days to expiration — rapid theta decay works in favor of the premium seller"
        elif days_to_exp <= 21:
            theta_note = f"{days_to_exp} days to expiration — theta decay accelerating in the seller's favor, with decay steepest in the final week"
        else:
            theta_note = f"{days_to_exp} days to expiration — slower initial theta accrual, acceleration begins around day {days_to_exp - 7}"
    else:
        if days_to_exp <= 7:
            theta_note = f"{days_to_exp} days to expiration — theta decay is severe, position requires immediate movement"
        elif days_to_exp <= 14:
            theta_note = f"{days_to_exp} days to expiration — theta decay accelerating, movement needed within first week"
        elif days_to_exp <= 21:
            theta_note = f"{days_to_exp} days to expiration — moderate theta burn, decay accelerates in final week"
        else:
            theta_note = f"{days_to_exp} days to expiration — manageable theta decay, acceleration begins around day {days_to_exp - 7}"

    # Step 4: build rigid payload
    payload = {
        "ticker": ticker,
        "current_price": options_data["current_price"],
        "strike": strike,
        "direction": direction,
        "action": action,
        "position_type": f"{stance}_{direction.lower()}",
        "days_to_exp": days_to_exp,
        "required_move_pct": options_data["required_move_pct"],
        "expected_move_pct": expected,
        "historical_probability": options_data["historical_probability"],
        "hit_count": options_data["hit_count"],
        "total_windows": options_data["total_windows"],
        "data_confidence": options_data["data_confidence"],
        "vol_30d": options_data["vol_30d"],
        "vol_90d": options_data["vol_90d"],
        "implied_vol": options_data["implied_vol"],
        "signal_count": signal_count,
        "signal_score": signal_score,
        "edge_ratio": edge_ratio,
        "edge_rating": edge_rating,
        "key_conflict": key_conflict,
        "theta_note": theta_note,
        "first_trade_price": options_data.get("first_trade_price"),
        "pct_from_first_trade": options_data.get("pct_from_first_trade"),
        "trading_days_available": options_data.get("trading_days_available"),
        "assignment_probability": options_data.get("assignment_probability"),
        "expire_worthless_probability": options_data.get("expire_worthless_probability"),
        "credit_received": options_data.get("credit_received"),
        "breakeven_price": options_data.get("breakeven_price"),
        "assignment_risk": options_data.get("assignment_risk"),
        "loss_profile": options_data.get("loss_profile"),
        "signals": {
            "sentiment": {"aligned": sentiment_aligned, "note": sentiment_note},
            "technical": {"aligned": technical_aligned, "note": technical_note},
            "macro": {"aligned": macro_aligned, "note": macro_note},
            "risk": {"aligned": risk_aligned, "note": risk_note},
            "rsi": {"aligned": rsi_aligned, "note": rsi_note}
        }
    }

    # Step 5: load universal formatter prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    if is_sell:
        bottom_line_spec = "3 sentences max. State the signal score, the credit received and breakeven if available, the probability the option expires worthless, and where the strike sits relative to the expected move."
    else:
        bottom_line_spec = "3 sentences max. State signal score, compare required vs expected move with exact numbers, give clear verdict on setup strength."

    output_schema = """{
  "bottom_line": "%s",
  "signal_breakdown": {
    "sentiment": {"aligned": true/false, "note": "exact note from payload"},
    "technical": {"aligned": true/false, "note": "exact note from payload"},
    "macro": {"aligned": true/false, "note": "exact note from payload"},
    "risk": {"aligned": true/false, "note": "exact note from payload"},
    "rsi": {"aligned": true/false, "note": "exact note from payload"}
  }
}""" % bottom_line_spec

    user_message = f"""Format this pre-calculated options data into the required JSON structure.
This is a {position_label.upper()} position — the trader is {"SELLING" if is_sell else "BUYING"} this contract.
All scores, ratings, signal alignments, and notes are mathematically determined — use them exactly as provided.
The signal_breakdown notes must be taken directly from the signals field in the payload.
Do not add external analysis. Format only.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    result = call_claude_json(client, system_prompt, user_message, SCHEMA, f"options_agent_{ticker}")
    if result is None:
        result = {
            "bottom_line": f"{signal_score}. Strike sits {required}% away versus a {expected}% expected move over {days_to_exp} days.",
            "signal_breakdown": payload["signals"]
        }

    # Override ALL scores with Python calculated values
    result["signal_score"] = signal_score
    result["historical_probability"] = f"{options_data['historical_probability']}%"
    result["edge_ratio"] = str(edge_ratio)
    result["edge_rating"] = edge_rating
    result["key_conflict"] = key_conflict
    result["time_decay_note"] = theta_note
    result["action"] = action
    result["position_type"] = f"{stance}_{direction.lower()}"
    result["credit_received"] = options_data.get("credit_received")
    result["breakeven_price"] = options_data.get("breakeven_price")
    result["assignment_risk"] = options_data.get("assignment_risk")
    result["expire_worthless_probability"] = options_data.get("expire_worthless_probability")
    result["loss_profile"] = options_data.get("loss_profile")
    result["raw_data"] = options_data
    result["alternatives"] = alternatives

    # Opposite direction context — pure Python, no Claude
    opposite_context = get_opposite_direction_context(
        ticker, strike, days_to_exp, direction
    )
    result["opposite_context"] = opposite_context
    result["opposite_direction"] = "call" if direction.lower() == "put" else "put"
    result["disclaimer"] = "Research only. Not financial advice. All metrics are mathematically calculated."

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result, default=str)
    )

    logger.info(f"Options agent complete for {ticker} ({position_label})")
    return result


def print_options_brief(result: dict):
    raw = result["raw_data"]
    sb = result["signal_breakdown"]
    action = result.get("action", "buy").upper()

    print("\n" + "="*60)
    print(f"OPTIONS BRIEF: {action} {raw['ticker']} ${raw['strike']} {raw['direction'].upper()} {raw['days_to_exp']}d")
    print(f"Current Price: ${raw['current_price']}")
    print("="*60)
    print(f"\nSIGNAL SCORE:   {result['signal_score']}")
    prob_label = "ASSIGNMENT PROB" if result.get("action") == "sell" else "HIST. PROB"
    print(f"{prob_label:<15} {result['historical_probability']}")
    print(f"MOVE NEEDED:    {raw['required_move_pct']}%  vs {raw['expected_move_pct']}% expected")
    print(f"EDGE RATIO:     {result['edge_ratio']}  ({result['edge_rating']})")

    if result.get("action") == "sell":
        print(f"CREDIT:         ${result.get('credit_received')}")
        print(f"BREAKEVEN:      ${result.get('breakeven_price')}")
        print(f"EXPIRE WORTHLESS: {result.get('expire_worthless_probability')}%")
        print(f"ASSIGNMENT RISK:  {result.get('assignment_risk')}")

    print("\n" + "-"*60)
    print("BOTTOM LINE:")
    print(result['bottom_line'])
    print("\n" + "-"*60)
    print("SIGNAL BREAKDOWN:")
    for name, sig in sb.items():
        icon = "OK " if sig["aligned"] else "!! "
        print(f"  {icon} {name:<12} -> {sig['note']}")
    print("\n" + "-"*60)
    print("TIME DECAY:")
    print(f"  {result['time_decay_note']}")

    if result.get("loss_profile"):
        print("\nLOSS PROFILE:")
        print(f"  {result['loss_profile']}")

    if result['key_conflict'] and result['key_conflict'].lower() != "none":
        print("\n" + "-"*60)
        print(f"!! KEY CONFLICT: {result['key_conflict']}")
    print("\n" + "="*60)
    print(result['disclaimer'])
    print("="*60)


if __name__ == "__main__":
    ticker = input("Ticker: ").strip()
    action = input("Action (buy/sell): ").strip().lower() or "buy"
    strike = float(input("Strike price: $"))
    days = int(input("Days to expiration: "))
    direction = input("Direction (put/call): ").strip().lower()

    print("\nRunning full analysis pipeline first...")
    from orchestrator import run_full_analysis
    full_analysis = run_full_analysis(ticker)

    print("Running options context analysis...")
    result = run_options_agent(ticker, strike, days, direction, other_agents=full_analysis, action=action)
    print_options_brief(result)