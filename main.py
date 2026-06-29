import sys
from utils.logger import get_logger
from utils.input_validator import validate_ticker
from database.db import initialize_db

logger = get_logger(__name__)


def main():
    initialize_db()

    print("\n" + "="*60)
    print("  FINANCIAL RESEARCH AGENT SYSTEM")
    print("  Powered by Claude + Live Market Data")
    print("="*60)
    print("\nWhat would you like to do?")
    print("  1.  Full research brief")
    print("  2.  Options context analysis")
    print("  3.  Exit")
    print("")

    choice = input("Enter choice (1/2/3): ").strip()

    if choice == "1":
        ticker = input("Enter ticker: ").strip()
        ticker = validate_ticker(ticker)

        print(f"\nRunning full analysis for {ticker}...")

        from orchestrator import run_full_analysis
        from agents.report_agent import run_report_agent, print_report

        results = run_full_analysis(ticker)
        report = run_report_agent(results)
        print_report(ticker, report)

    elif choice == "2":
        ticker = input("Enter ticker: ").strip()
        ticker = validate_ticker(ticker)
        strike = float(input("Strike price: $"))
        days = int(input("Days to expiration: "))
        direction = input("Direction (put/call): ").strip().lower()

        print(f"\nRunning full analysis + options context for {ticker}...")

        from orchestrator import run_full_analysis
        from agents.options_context_agent import run_options_agent, print_options_brief

        results = run_full_analysis(ticker)
        result = run_options_agent(ticker, strike, days, direction, other_agents=results)
        print_options_brief(result)

    elif choice == "3":
        print("Goodbye.")
        sys.exit(0)

    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()