import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.options_tools import get_options_context, get_alternative_scenarios, get_opposite_direction_context
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_options_agent(ticker: str, strike: float, days_to_exp: int, direction: str, other_agents: dict = None) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running options agent for {ticker} ${strike} {direction} {days_to_exp}d")

    # Step 1: get options data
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

    # Signal score — pure Python
    signal_count = 0

    if (is_put and "bear" in sentiment_score.lower()) or (is_call and "bull" in sentiment_score.lower()):
        signal_count += 1
        sentiment_aligned = True
        sentiment_note = f"{sentiment_score} sentiment aligns with {direction} direction"
    else:
        sentiment_aligned = False
        sentiment_note = f"{sentiment_score} sentiment does not support {direction} direction"

    if (is_put and "bear" in technical_rating.lower()) or (is_call and "bull" in technical_rating.lower()):
        signal_count += 1
        technical_aligned = True
        technical_note = f"Bearish technicals align with {direction} direction, RSI {rsi_val} — {rsi_interp}"
    else:
        technical_aligned = False
        technical_note = f"{technical_rating} technicals do not support {direction} direction, RSI {rsi_val} — {rsi_interp}"

    if (is_put and "risk-off" in macro_env.lower()) or (is_call and "risk-on" in macro_env.lower()):
        signal_count += 1
        macro_aligned = True
        macro_note = f"{macro_env} macro environment supports {direction} direction"
    else:
        macro_aligned = False
        macro_note = f"{macro_env} macro environment does not support {direction} direction"

    # Risk — always neutral for direction
    risk_aligned = False
    risk_note = f"{risk_rating} risk rating — volatility {options_data.get('vol_30d', 0)}% favors movement but not direction"

    # RSI directional signal
    try:
        rsi_num = float(rsi_val) if rsi_val else 50
        if is_put and rsi_num > 65:
            signal_count += 1
            rsi_aligned = True
            rsi_note = f"RSI {rsi_num} overbought — supports downside put thesis"
        elif is_call and rsi_num < 35:
            signal_count += 1
            rsi_aligned = True
            rsi_note = f"RSI {rsi_num} oversold — supports upside call thesis"
        elif is_put and rsi_num < 35:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} oversold — potential bounce conflicts with put thesis"
        elif is_call and rsi_num > 65:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} overbought — potential pullback conflicts with call thesis"
        else:
            rsi_aligned = False
            rsi_note = f"RSI {rsi_num} neutral — no directional bias for {direction}"
    except:
        rsi_aligned = False
        rsi_note = "RSI unavailable"

    direction_label = "Bearish" if is_put else "Bullish"
    signal_score = f"{signal_count}/5 {direction_label}"

    # Edge ratio — pure Python
    expected = options_data.get("expected_move_pct", 0)
    required = abs(options_data.get("required_move_pct", 1))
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
    if is_put and rsi_num < 35:
        conflicts.append(f"RSI {rsi_num} oversold creates bounce risk opposing put thesis")
    if is_call and rsi_num > 65:
        conflicts.append(f"RSI {rsi_num} overbought creates pullback risk opposing call thesis")
    if is_put and "risk-on" in macro_env.lower():
        conflicts.append(f"Risk-On macro environment opposes bearish put thesis")
    if is_call and "risk-off" in macro_env.lower():
        conflicts.append(f"Risk-Off macro environment opposes bullish call thesis")
    if edge_ratio < 1.0:
        conflicts.append(f"Required move {required}% exceeds expected move {expected}% — unfavorable edge")

    key_conflict = conflicts[0] if conflicts else "None"

    # Theta decay note — Python calculates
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

    output_schema = """{
  "bottom_line": "3 sentences max. State signal score, compare required vs expected move with exact numbers, give clear verdict on setup strength.",
  "signal_breakdown": {
    "sentiment": {"aligned": true/false, "note": "exact note from payload"},
    "technical": {"aligned": true/false, "note": "exact note from payload"},
    "macro": {"aligned": true/false, "note": "exact note from payload"},
    "risk": {"aligned": true/false, "note": "exact note from payload"},
    "rsi": {"aligned": true/false, "note": "exact note from payload"}
  }
}"""

    user_message = f"""Format this pre-calculated options data into the required JSON structure.
All scores, ratings, signal alignments, and notes are mathematically determined — use them exactly as provided.
The signal_breakdown notes must be taken directly from the signals field in the payload.
Do not add external analysis. Format only.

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
    raw_text = validate_output(raw_text, context=f"options_agent_{ticker}")
    result = json.loads(raw_text)

    # Override ALL scores with Python calculated values
    result["signal_score"] = signal_score
    result["historical_probability"] = f"{options_data['historical_probability']}%"
    result["edge_ratio"] = str(edge_ratio)
    result["edge_rating"] = edge_rating
    result["key_conflict"] = key_conflict
    result["time_decay_note"] = theta_note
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

    logger.info(f"Options agent complete for {ticker}")
    return result


def print_options_brief(result: dict):
    raw = result["raw_data"]
    sb = result["signal_breakdown"]

    print("\n" + "="*60)
    print(f"OPTIONS BRIEF: {raw['ticker']} ${raw['strike']} {raw['direction'].upper()} {raw['days_to_exp']}d")
    print(f"Current Price: ${raw['current_price']}")
    print("="*60)
    print(f"\nSIGNAL SCORE:   {result['signal_score']}")
    print(f"HIST. PROB:     {result['historical_probability']}")
    print(f"MOVE NEEDED:    {raw['required_move_pct']}%  vs {raw['expected_move_pct']}% expected")
    print(f"EDGE RATIO:     {result['edge_ratio']}  ({result['edge_rating']})")
    print("\n" + "-"*60)
    print("BOTTOM LINE:")
    print(result['bottom_line'])
    print("\n" + "-"*60)
    print("SIGNAL BREAKDOWN:")
    for name, sig in sb.items():
        icon = "✓" if sig["aligned"] else "⚠️ "
        print(f"  {icon}  {name:<12} → {sig['note']}")
    print("\n" + "-"*60)
    print("TIME DECAY:")
    print(f"  {result['time_decay_note']}")
    if result['key_conflict'] and result['key_conflict'].lower() != "none":
        print("\n" + "-"*60)
        print(f"⚠️  KEY CONFLICT: {result['key_conflict']}")
    print("\n" + "="*60)
    print(result['disclaimer'])
    print("="*60)


if __name__ == "__main__":
    ticker = input("Ticker: ").strip()
    strike = float(input("Strike price: $"))
    days = int(input("Days to expiration: "))
    direction = input("Direction (put/call): ").strip().lower()

    print("\nRunning full analysis pipeline first...")
    from orchestrator import run_full_analysis
    full_analysis = run_full_analysis(ticker)

    print("Running options context analysis...")
    result = run_options_agent(ticker, strike, days, direction, other_agents=full_analysis)
    print_options_brief(result)