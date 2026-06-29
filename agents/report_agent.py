import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY, MODEL
from utils.logger import get_logger
from utils.audit_log import log_analysis

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_report_agent(analysis_results: dict) -> dict:
    """
    Takes the combined output of all agents and uses Claude
    to synthesize a final research brief.
    """
    ticker = analysis_results["ticker"]
    logger.info(f"Generating final report for {ticker}")

    # Load prompt
    with open("prompts/report_agent.txt", "r") as f:
        system_prompt = f.read()

    # Build the message
    market = analysis_results["market"]
    sentiment = analysis_results["sentiment"]
    technical = analysis_results["technical"]
    macro = analysis_results["macro"]
    risk = analysis_results["risk"]

    user_message = f"""Generate a research brief for {ticker} based on the following agent outputs:

MARKET DATA:
{market.summary}
Key observations: {", ".join(market.key_observations)}

SENTIMENT ANALYSIS:
Score: {sentiment['sentiment_score']}
{sentiment['summary']}
Key drivers: {", ".join(sentiment['key_drivers'])}
Risk flags: {", ".join(sentiment['risk_flags']) if sentiment['risk_flags'] else 'None'}

TECHNICAL ANALYSIS:
Rating: {technical['technical_rating']}
RSI: {technical['rsi_interpretation']}
{technical['summary']}

MACRO ENVIRONMENT:
{macro['macro_environment']}
{macro['summary']}
Yield curve: {macro['yield_curve_status']}

RISK ASSESSMENT:
Rating: {risk['risk_rating']}
{risk['summary']}
Risk flags: {", ".join(risk['risk_flags']) if risk['risk_flags'] else 'None'}

Synthesize all of this into a final research brief in the JSON format specified."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}]
    )

    raw_text = response.content[0].text.strip()
    raw_text = raw_text.replace("```json", "").replace("```", "").strip()
    result = json.loads(raw_text)

    # Audit log
    log_analysis(
        ticker=ticker,
        data_used={"all_agents": "combined"},
        analysis=json.dumps(result)
    )

    logger.info(f"Report generated for {ticker}")
    return result

def print_report(ticker: str, report: dict):
    print("\n" + "="*60)
    print(f"RESEARCH BRIEF: {ticker}")
    print(f"Generated: {datetime.now().strftime('%B %d, %Y %I:%M %p')}")
    print("="*60)

    print(f"\nEXECUTIVE SUMMARY")
    print("-"*60)
    print(report['executive_summary'])

    print(f"\nKEY FINDINGS")
    print("-"*60)
    for finding in report['key_findings']:
        print(f"  • {finding}")

    if report['areas_of_concern']:
        print(f"\nAREAS OF CONCERN")
        print("-"*60)
        for concern in report['areas_of_concern']:
            print(f"  ⚠️  {concern}")

    print(f"\nMACRO CONTEXT")
    print("-"*60)
    print(report['macro_context'])

    print(f"\n{'='*60}")
    print(report['disclaimer'])
    print("="*60)

if __name__ == "__main__":
    from utils.input_validator import validate_ticker
    from orchestrator import run_full_analysis

    ticker = input("Enter a stock ticker: ")
    ticker = validate_ticker(ticker)

    print("\nRunning full analysis pipeline...")
    analysis = run_full_analysis(ticker)

    print("Generating final report...")
    report = run_report_agent(analysis)

    print("\n" + "="*60)
    print(f"RESEARCH BRIEF: {ticker}")
    print(f"Generated: {datetime.now().strftime('%B %d, %Y %I:%M %p')}")
    print("="*60)

    print(f"\nEXECUTIVE SUMMARY")
    print("-"*60)
    print(report['executive_summary'])

    print(f"\nKEY FINDINGS")
    print("-"*60)
    for finding in report['key_findings']:
        print(f"  • {finding}")

    if report['areas_of_concern']:
        print(f"\nAREAS OF CONCERN")
        print("-"*60)
        for concern in report['areas_of_concern']:
            print(f"  ⚠️  {concern}")

    print(f"\nMACRO CONTEXT")
    print("-"*60)
    print(report['macro_context'])

    print(f"\n{'='*60}")
    print(report['disclaimer'])
    print("="*60)