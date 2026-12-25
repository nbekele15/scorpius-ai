import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from tools.macro_tools import get_macro_data
from utils.logger import get_logger
from utils.audit_log import log_analysis
from utils.output_validator import build_payload
from utils.claude_json import call_claude_json

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SCHEMA = {
    "type": "object",
    "properties": {
        "macro_environment": {"type": "string", "enum": ["Risk-On", "Neutral", "Risk-Off"]},
        "summary": {"type": "string"},
        "key_observations": {"type": "array", "items": {"type": "string"}},
        "yield_curve_status": {"type": "string", "enum": ["Normal", "Flat", "Inverted"]},
    },
    "required": ["macro_environment", "summary", "key_observations", "yield_curve_status"],
    "additionalProperties": False,
}


def _fallback(p: dict) -> dict:
    """Plain result built from Python-computed values when Claude's output is unusable."""
    return {
        "macro_environment": p["macro_environment"],
        "summary": (f"The macro environment is {p['macro_environment']}, with VIX at {p['vix']} "
                    f"({p['vix_label']}) and a {p['yield_curve_status'].lower()} yield curve."),
        "key_observations": [
            f"10Y yield {p['yield_10y']}%, 2Y yield {p['yield_2y']}% (spread {p['yield_curve']})",
            f"VIX {p['vix']}: {p['vix_level']}",
            f"S&P 500 5-day change: {p['sp500_5d_change']}%",
        ],
        "yield_curve_status": p["yield_curve_status"],
    }


def run_macro_agent() -> dict:
    logger.info("Running macro agent")

    # Step 1: fetch macro data
    macro_data = get_macro_data()

    # Step 2: Python determines all classifications deterministically
    vix = macro_data.get("vix", 18)
    yield_curve = macro_data.get("yield_curve", 0)
    sp500_change = macro_data.get("sp500_5d_change", 0)

    # VIX classification
    if vix > 30:
        vix_level = "High Fear"
        vix_label = "elevated fear"
    elif vix > 20:
        vix_level = "Elevated"
        vix_label = "elevated uncertainty"
    else:
        vix_level = "Low Fear"
        vix_label = "calm"

    # Yield curve classification
    if yield_curve > 0.5:
        yield_curve_status = "Normal"
    elif yield_curve > -0.1:
        yield_curve_status = "Flat"
    else:
        yield_curve_status = "Inverted"

    # Market environment — Python decides
    risk_off_signals = 0
    risk_on_signals = 0

    if vix > 20:
        risk_off_signals += 1
    else:
        risk_on_signals += 1

    if yield_curve_status == "Inverted":
        risk_off_signals += 1
    else:
        risk_on_signals += 1

    if sp500_change < -1:
        risk_off_signals += 1
    elif sp500_change > 1:
        risk_on_signals += 1

    if risk_off_signals > risk_on_signals:
        macro_environment = "Risk-Off"
    elif risk_on_signals > risk_off_signals:
        macro_environment = "Risk-On"
    else:
        macro_environment = "Neutral"

    # Step 3: build rigid payload
    payload = {
        "yield_10y": macro_data.get("yield_10y"),
        "yield_2y": macro_data.get("yield_2y"),
        "yield_curve": yield_curve,
        "yield_curve_status": yield_curve_status,
        "vix": vix,
        "vix_level": vix_level,
        "vix_label": vix_label,
        "sp500": macro_data.get("sp500"),
        "sp500_5d_change": sp500_change,
        "dxy": macro_data.get("dxy"),
        "macro_environment": macro_environment,
        "risk_off_signals": risk_off_signals,
        "risk_on_signals": risk_on_signals
    }

    # Step 4: load universal formatter prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "macro_environment": "Risk-On | Neutral | Risk-Off",
  "summary": "2-3 sentences describing only what the macro data shows",
  "key_observations": ["observation 1", "observation 2", "observation 3"],
  "yield_curve_status": "Normal | Flat | Inverted"
}"""

    user_message = f"""Format this pre-calculated macro data into the required JSON structure.
The macro_environment and yield_curve_status fields are mathematically determined — use them exactly as provided.
Use only the data provided. Do not add external analysis.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    result = call_claude_json(client, system_prompt, user_message, SCHEMA, "macro_agent") \
        or _fallback(payload)

    # Override with Python calculated values
    result["macro_environment"] = macro_environment
    result["yield_curve_status"] = yield_curve_status

    log_analysis(
        ticker="MACRO",
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Macro agent complete: {macro_environment}")
    return result


if __name__ == "__main__":
    result = run_macro_agent()
    print(f"\nEnvironment: {result['macro_environment']}")
    print(f"Yield Curve: {result['yield_curve_status']}")
    print(f"{result['summary']}")