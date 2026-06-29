import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.options_tools import get_options_context
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_options_agent(ticker: str, strike: float, days_to_exp: int, direction: str, other_agents: dict = None) -> dict:
    """
    Analyzes options context for a specific contract.
    Optionally takes in other agent results for directional alignment.
    """
    ticker = validate_ticker(ticker)
    logger.info(f"Running options agent for {ticker} ${strike} {direction} {days_to_exp}d")

    # Step 1: get options data
    options_data = get_options_context(ticker, strike, days_to_exp, direction)

    # Step 2: load prompt
    with open("prompts/options_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: build message
    alignment_context = f"""
Other Agent Outputs for context:
- Sentiment: {other_agents.get('sentiment', {}).get('sentiment_score', 'N/A')}
- Technical: {other_agents.get('technical', {}).get('technical_rating', 'N/A')}
- RSI Value: {other_agents.get('technical', {}).get('rsi_value', 'N/A')}
- RSI Interpretation: {other_agents.get('technical', {}).get('rsi_interpretation', 'N/A')}
- Risk Rating: {other_agents.get('risk', {}).get('risk_rating', 'N/A')}
- Macro: {other_agents.get('macro', {}).get('macro_environment', 'N/A')}
- Volatility: {other_agents.get('risk', {}).get('volatility', 'N/A')}
"""

    user_message = f"""Analyze this options position context for {ticker}:

Current Price: ${options_data['current_price']}
Strike Price: ${options_data['strike']}
Direction: {options_data['direction'].upper()}
Days to Expiration: {options_data['days_to_exp']}

Required Move: ${options_data['required_move_dollars']} ({options_data['required_move_pct']}%)
Historical Probability: {options_data['historical_probability']}% 
(Hit {options_data['hit_count']} out of {options_data['total_windows']} similar {options_data['days_to_exp']}-day windows over past year)

Volatility Context:
- 30-day volatility: {options_data['vol_30d']}%
- 90-day volatility: {options_data['vol_90d']}%
- Expected move in {options_data['days_to_exp']} days (based on vol): {options_data['expected_move_pct']}%
- Average historical {options_data['days_to_exp']}-day move: {options_data['avg_historical_move_pct']}%
- Largest historical {options_data['days_to_exp']}-day move: {options_data['max_historical_move_pct']}%

{alignment_context}

Provide full options context in the JSON format specified."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    result = json.loads(raw_text)

    # Add raw data to result
    result["raw_data"] = options_data

    # Audit log
    log_analysis(
        ticker=ticker,
        data_used=options_data,
        analysis=json.dumps(result)
    )

    logger.info(f"Options analysis complete for {ticker}")
    return result

def print_options_brief(result: dict):
    raw = result["raw_data"]
    sb = result["signal_breakdown"]

    print("\n" + "="*60)
    print(f"OPTIONS BRIEF: {raw['ticker']} ${raw['strike']} {raw['direction'].upper()} {raw['days_to_exp']}d")
    print(f"Current Price: ${raw['current_price']}")
    print("="*60)

    print(f"\nSIGNAL SCORE:   {result['signal_score']}")
    print(f"HIST. PROB:     {result['historical_probability']}  ({raw['hit_count']}/{raw['total_windows']} windows)")
    print(f"MOVE NEEDED:    {raw['required_move_pct']}%  vs {raw['expected_move_pct']}% expected")
    print(f"EDGE RATIO:     {result['edge_ratio']}  ({result['edge_rating']})")

    print("\n" + "-"*60)
    print("BOTTOM LINE:")
    print(result['bottom_line'])

    print("\n" + "-"*60)
    print("SIGNAL BREAKDOWN:")
    signals = [
        ("Sentiment", sb["sentiment"]),
        ("Technical", sb["technical"]),
        ("Macro",     sb["macro"]),
        ("Risk",      sb["risk"]),
        ("RSI",       sb["rsi"]),
    ]
    for name, sig in signals:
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

    raw = result["raw_data"]
    sb = result["signal_breakdown"]

    print("\n" + "="*60)
    print(f"OPTIONS BRIEF: {ticker} ${raw['strike']} {direction.upper()} {raw['days_to_exp']}d")
    print(f"Current Price: ${raw['current_price']}")
    print("="*60)

    print(f"\nSIGNAL SCORE:   {result['signal_score']}")
    print(f"HIST. PROB:     {result['historical_probability']}  ({raw['hit_count']}/{raw['total_windows']} windows)")
    print(f"MOVE NEEDED:    {raw['required_move_pct']}%  vs {raw['expected_move_pct']}% expected")
    print(f"EDGE RATIO:     {result['edge_ratio']}  ({result['edge_rating']})")

    print("\n" + "-"*60)
    print("BOTTOM LINE:")
    print(result['bottom_line'])

    print("\n" + "-"*60)
    print("SIGNAL BREAKDOWN:")
    signals = [
        ("Sentiment", sb["sentiment"]),
        ("Technical", sb["technical"]),
        ("Macro",     sb["macro"]),
        ("Risk",      sb["risk"]),
        ("RSI",       sb["rsi"]),
    ]
    for name, sig in signals:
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