import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from tools.risk_tools import get_risk_metrics
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from utils.audit_log import log_analysis
from utils.output_validator import build_payload
from utils.claude_json import call_claude_json

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SCHEMA = {
    "type": "object",
    "properties": {
        "risk_rating": {"type": "string", "enum": ["Low", "Medium", "High"]},
        "summary": {"type": "string"},
        "key_observations": {"type": "array", "items": {"type": "string"}},
        "risk_flags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["risk_rating", "summary", "key_observations", "risk_flags"],
    "additionalProperties": False,
}


def _fallback(p: dict) -> dict:
    """Plain result built from Python-computed values when Claude's output is unusable."""
    return {
        "risk_rating": p["risk_rating"],
        "summary": (f"{p['ticker']} carries a {p['risk_rating']} risk rating, with {p['volatility_label']} "
                    f"annual volatility of {p['volatility_annual']}% and a beta of {p['beta']} "
                    f"({p['beta_label']})."),
        "key_observations": [
            f"Maximum drawdown {p['max_drawdown']}%, currently {p['current_drawdown']}% from peak",
            f"Sharpe ratio {p['sharpe_ratio']}",
            f"Volatility trend: {p['volatility_trend']}",
        ],
        "risk_flags": p["risk_flags"],
    }


def run_risk_agent(ticker: str) -> dict:
    ticker = validate_ticker(ticker)
    logger.info(f"Running risk agent for {ticker}")

    # Step 1: fetch risk metrics
    risk_data = get_risk_metrics(ticker)

    # Step 2: Python determines all ratings deterministically
    volatility = risk_data.get("volatility_annual", 0)
    beta = risk_data.get("beta", 1)
    sharpe = risk_data.get("sharpe_ratio", 0)
    max_drawdown = risk_data.get("max_drawdown", 0)
    current_drawdown = risk_data.get("current_drawdown", 0)
    vol_trend = risk_data.get("volatility_trend", "Stable")

    # Risk rating — Python decides
    risk_score = 0

    if volatility > 40:
        risk_score += 2
    elif volatility > 20:
        risk_score += 1

    if abs(beta) > 1.5:
        risk_score += 2
    elif abs(beta) > 1.0:
        risk_score += 1

    if sharpe < 0:
        risk_score += 2
    elif sharpe < 0.5:
        risk_score += 1

    if max_drawdown < -30:
        risk_score += 2
    elif max_drawdown < -15:
        risk_score += 1

    if risk_score >= 5:
        risk_rating = "High"
    elif risk_score >= 2:
        risk_rating = "Medium"
    else:
        risk_rating = "Low"

    # Beta classification
    if abs(beta) > 2.0:
        beta_label = "extremely high sensitivity to market moves"
    elif abs(beta) > 1.5:
        beta_label = "high sensitivity to market moves"
    elif abs(beta) > 1.0:
        beta_label = "above-average sensitivity to market moves"
    elif abs(beta) > 0.5:
        beta_label = "below-average sensitivity to market moves"
    else:
        beta_label = "low sensitivity to market moves"

    # Volatility classification
    if volatility > 60:
        vol_label = "extremely high"
    elif volatility > 40:
        vol_label = "high"
    elif volatility > 20:
        vol_label = "moderate"
    else:
        vol_label = "low"

    # Risk flags — Python identifies these
    risk_flags = []
    if volatility > 50:
        risk_flags.append(f"Annual volatility of {volatility}% is extremely elevated")
    if max_drawdown < -30:
        risk_flags.append(f"Maximum drawdown of {max_drawdown}% indicates significant historical loss potential")
    if sharpe < 0:
        risk_flags.append(f"Negative Sharpe ratio of {sharpe} indicates poor risk-adjusted returns")
    if abs(beta) > 2:
        risk_flags.append(f"Beta of {beta} indicates extreme market sensitivity")
    if current_drawdown < -20:
        risk_flags.append(f"Currently {current_drawdown}% below recent peak")

    # Step 3: build rigid payload
    payload = {
        "ticker": ticker,
        "volatility_annual": volatility,
        "volatility_30d": risk_data.get("volatility_30d"),
        "volatility_90d": risk_data.get("volatility_90d"),
        "volatility_trend": vol_trend,
        "volatility_label": vol_label,
        "max_drawdown": max_drawdown,
        "current_drawdown": current_drawdown,
        "beta": beta,
        "beta_label": beta_label,
        "annual_return": risk_data.get("annual_return"),
        "sharpe_ratio": sharpe,
        "risk_rating": risk_rating,
        "risk_score": risk_score,
        "risk_flags": risk_flags
    }

    # Step 4: load universal formatter prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "risk_rating": "Low | Medium | High",
  "summary": "2-3 sentences describing only what the risk metrics show",
  "key_observations": ["observation 1", "observation 2", "observation 3"],
  "risk_flags": ["flag 1"] or []
}"""

    user_message = f"""Format this pre-calculated risk data into the required JSON structure.
The risk_rating field is mathematically determined — use it exactly as provided.
The risk_flags list is pre-calculated — use it exactly as provided, do not add new flags.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    result = call_claude_json(client, system_prompt, user_message, SCHEMA, f"risk_agent_{ticker}") \
        or _fallback(payload)

    # Override with Python calculated values
    result["risk_rating"] = risk_rating
    result["risk_flags"] = risk_flags
    result["volatility"] = volatility

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Risk agent complete for {ticker}: {risk_rating}")
    return result


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    result = run_risk_agent(ticker)
    print(f"\nRisk Rating: {result['risk_rating']}")
    print(f"{result['summary']}")
    for obs in result['key_observations']:
        print(f"  • {obs}")
    if result['risk_flags']:
        print("\nRisk Flags:")
        for flag in result['risk_flags']:
            print(f"  ⚠️  {flag}")