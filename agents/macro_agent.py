import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.macro_tools import get_macro_data
from utils.logger import get_logger
from utils.audit_log import log_analysis
from utils.output_validator import validate_output, build_payload

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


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

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        thinking={"type": "between_tools"},
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = "".join(b.text for b in response.content if b.type == "text").strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    raw_text = validate_output(raw_text, context="macro_agent")
    result = json.loads(raw_text)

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