import concurrent.futures
from datetime import datetime
from utils.logger import get_logger
from agents.market_data_agent import run_market_agent
from agents.sentiment_agent import run_sentiment_agent
from agents.technical_agent import run_technical_agent
from agents.macro_agent import run_macro_agent
from agents.risk_agent import run_risk_agent
from database.db import initialize_db, save_analysis

logger = get_logger(__name__)

initialize_db()

def run_full_analysis(ticker: str) -> dict:
    """
    Runs all agents in parallel for a given ticker.
    Returns a combined results dict for the report agent.
    """
    logger.info(f"Starting full analysis for {ticker}")
    start_time = datetime.now()

    # Run ticker-specific agents in parallel
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        market_future = executor.submit(run_market_agent, ticker)
        sentiment_future = executor.submit(run_sentiment_agent, ticker)
        technical_future = executor.submit(run_technical_agent, ticker)
        risk_future = executor.submit(run_risk_agent, ticker)

        market_result = market_future.result()
        sentiment_result = sentiment_future.result()
        technical_result = technical_future.result()
        risk_result = risk_future.result()

    # Macro runs separately — no ticker needed
    macro_result = run_macro_agent()

    elapsed = round((datetime.now() - start_time).total_seconds(), 2)
    logger.info(f"Full analysis complete for {ticker} in {elapsed}s")

    results = {
        "ticker": ticker,
        "timestamp": datetime.now().isoformat(),
        "elapsed_seconds": elapsed,
        "market": market_result,
        "sentiment": sentiment_result,
        "technical": technical_result,
        "macro": macro_result,
        "risk": risk_result
    }

    results["analysis_id"] = save_analysis(ticker, results)

    return results


if __name__ == "__main__":
    ticker = input("Enter a stock ticker: ")
    results = run_full_analysis(ticker)

    print("\n" + "="*50)
    print(f"FULL ANALYSIS COMPLETE: {results['ticker']}")
    print(f"Completed in {results['elapsed_seconds']}s")
    print("="*50)
    print(f"\nMarket:    ${results['market'].summary[:80]}...")
    print(f"Sentiment: {results['sentiment']['sentiment_score']}")
    print(f"Technical: {results['technical']['technical_rating']}")
    print(f"Macro:     {results['macro']['macro_environment']}")
    print(f"Risk:      {results['risk']['risk_rating']}")
    print("="*50)
    print("\nRun report_agent.py for the full report.")