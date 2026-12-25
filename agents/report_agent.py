import json
from datetime import datetime
import anthropic

from config import ANTHROPIC_API_KEY
from utils.logger import get_logger
from utils.audit_log import log_analysis
from utils.output_validator import build_payload
from utils.claude_json import call_claude_json

logger = get_logger(__name__)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string"},
        "key_findings": {"type": "array", "items": {"type": "string"}},
        "areas_of_concern": {"type": "array", "items": {"type": "string"}},
        "macro_context": {"type": "string"},
        "disclaimer": {"type": "string"},
    },
    "required": ["executive_summary", "key_findings", "areas_of_concern", "macro_context", "disclaimer"],
    "additionalProperties": False,
}


def _fallback(p: dict) -> dict:
    """Plain report stitched from each agent's own summary when Claude's output is unusable."""
    s = p["signal_alignment"]
    return {
        "executive_summary": (f"{p['ticker']} signals: sentiment {s['sentiment']}, technicals {s['technical']}, "
                              f"macro {s['macro']}, risk {s['risk']}. {p['market']['summary']}"),
        "key_findings": [x for x in (p["sentiment"]["summary"], p["technical"]["summary"],
                                     p["risk"]["summary"]) if x],
        "areas_of_concern": p["areas_of_concern"],
        "macro_context": p["macro"]["summary"] or "",
        "disclaimer": "",  # overwritten below with the fixed disclaimer
    }


def run_report_agent(analysis_results: dict) -> dict:
    ticker = analysis_results["ticker"]
    logger.info(f"Generating final report for {ticker}")

    market = analysis_results["market"]
    sentiment = analysis_results["sentiment"]
    technical = analysis_results["technical"]
    macro = analysis_results["macro"]
    risk = analysis_results["risk"]

    # Step 1: Python assembles rigid payload from all agent outputs
    payload = {
        "ticker": ticker,
        "timestamp": analysis_results["timestamp"],
        "elapsed_seconds": analysis_results["elapsed_seconds"],

        # Market data — pre-calculated
        "market": {
            "summary": market.summary,
            "key_observations": market.key_observations
        },

        # Sentiment — pre-calculated
        "sentiment": {
            "score": sentiment.get("sentiment_score"),
            "summary": sentiment.get("summary"),
            "key_drivers": sentiment.get("key_drivers", []),
            "risk_flags": sentiment.get("risk_flags", [])
        },

        # Technical — pre-calculated
        "technical": {
            "rating": technical.get("technical_rating"),
            "rsi": technical.get("rsi_value"),
            "rsi_interpretation": technical.get("rsi_interpretation"),
            "summary": technical.get("summary"),
            "key_observations": technical.get("key_observations", [])
        },

        # Macro — pre-calculated
        "macro": {
            "environment": macro.get("macro_environment"),
            "yield_curve": macro.get("yield_curve_status"),
            "summary": macro.get("summary"),
            "key_observations": macro.get("key_observations", [])
        },

        # Risk — pre-calculated
        "risk": {
            "rating": risk.get("risk_rating"),
            "summary": risk.get("summary"),
            "key_observations": risk.get("key_observations", []),
            "risk_flags": risk.get("risk_flags", [])
        },

        # Pre-calculated signal alignment
        "signal_alignment": {
            "sentiment": sentiment.get("sentiment_score"),
            "technical": technical.get("technical_rating"),
            "macro": macro.get("macro_environment"),
            "risk": risk.get("risk_rating")
        },

        # Pre-calculated areas of concern
        "areas_of_concern": [
            flag for flag in (
                sentiment.get("risk_flags", []) +
                risk.get("risk_flags", [])
            ) if flag
        ]
    }

    # Step 2: load universal formatter prompt
    with open("prompts/formatter_prompt.txt", "r") as f:
        system_prompt = f.read()

    output_schema = """{
  "executive_summary": "3-4 sentences describing only what the combined agent data shows",
  "key_findings": ["finding 1", "finding 2", "finding 3", "finding 4"],
  "areas_of_concern": ["concern 1"] or [],
  "macro_context": "1-2 sentences on macro data only",
  "disclaimer": "This report is for research purposes only and does not constitute financial advice. All metrics are mathematically calculated. Past performance does not guarantee future results."
}"""

    user_message = f"""Format this pre-calculated multi-agent research data into the required JSON structure.
All ratings and scores are mathematically determined — use them exactly as provided.
Use only the data provided. Do not add external analysis or opinions.
The areas_of_concern field is pre-calculated — use it exactly as provided.

DATA:
{build_payload(payload)}

REQUIRED OUTPUT SCHEMA:
{output_schema}"""

    result = call_claude_json(client, system_prompt, user_message, SCHEMA, f"report_agent_{ticker}") \
        or _fallback(payload)

    # Override areas of concern with Python calculated list
    result["areas_of_concern"] = payload["areas_of_concern"]
    result["disclaimer"] = "This report is for research purposes only and does not constitute financial advice. All metrics are mathematically calculated. Past performance does not guarantee future results."
    result.setdefault("executive_summary", "Summary unavailable.")
    result.setdefault("key_findings", [])
    result.setdefault("macro_context", "")

    log_analysis(
        ticker=ticker,
        data_used=payload,
        analysis=json.dumps(result)
    )

    logger.info(f"Report agent complete for {ticker}")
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
    print_report(ticker, report)