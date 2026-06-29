import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from tools.macro_tools import get_macro_data
from utils.logger import get_logger
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_macro_agent() -> dict:
    """
    Fetches macro indicators and uses Claude to interpret
    the broader economic environment.
    """
    logger.info("Running macro agent")

    # Step 1: fetch macro data
    macro_data = get_macro_data()

    # Step 2: load prompt
    with open("prompts/macro_agent.txt", "r") as f:
        system_prompt = f.read()

    # Step 3: send to Claude
    user_message = f"""Here are the current macro indicators:

10-Year Treasury Yield: {macro_data['yield_10y']}%
2-Year Treasury Yield: {macro_data['yield_2y']}%
Yield Curve (10Y - 2Y): {macro_data['yield_curve']}%
VIX (Fear Index): {macro_data['vix']} — {macro_data['vix_environment']}
S&P 500: {macro_data['sp500']} ({macro_data['sp500_5d_change']}% this week)
Dollar Index (DXY): {macro_data['dxy']}

Analyze the macro environment and respond in the JSON format specified."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    result = json.loads(raw_text)

    # Step 4: audit log
    log_analysis(
        ticker="MACRO",
        data_used=macro_data,
        analysis=json.dumps(result)
    )

    logger.info(f"Macro analysis complete: {result['macro_environment']}")
    return result


if __name__ == "__main__":
    result = run_macro_agent()

    print("\n" + "="*50)
    print("MACRO ENVIRONMENT ANALYSIS")
    print("="*50)
    print(f"\nEnvironment: {result['macro_environment']}")
    print(f"Yield Curve: {result['yield_curve_status']}")
    print(f"\n{result['summary']}\n")
    print("Key Observations:")
    for obs in result['key_observations']:
        print(f"  • {obs}")
    print("="*50)