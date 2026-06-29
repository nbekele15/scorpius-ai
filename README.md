# Financial Research Agent System

An AI-powered financial research and analysis system built for independent financial advisors and RIAs. This system uses a multi-agent architecture powered by Claude to automate market research, sentiment analysis, risk assessment, and report generation.

---

## What This Does

Instead of manually pulling data from multiple sources and writing research reports by hand, this system:

1. Takes a stock ticker or portfolio from the advisor
2. Spins up specialized agents that each do one job
3. Agents fetch real market data, news, technicals, and macro context
4. Claude reasons over all of it
5. Generates a clean, advisor-friendly research report
6. Nothing goes to a client until the advisor approves it

---

## Who It's For

- Independent RIAs and financial advisors
- Anyone who needs professional-grade research without a Bloomberg Terminal
- Target price: $200-500/month (vs $24,000/year for Bloomberg)

---

## Project Structure

```
financial-agent/
│
├── agents/                    # The specialized AI agents
│   ├── market_data_agent.py   # Fetches price, volume, fundamentals
│   ├── sentiment_agent.py     # Analyzes news and sentiment
│   ├── technical_agent.py     # RSI, MACD, trend detection
│   ├── macro_agent.py         # CPI, Fed, yields, macro context
│   ├── risk_agent.py          # Volatility, drawdown, exposure
│   └── report_agent.py        # Generates final advisor report
│
├── tools/                     # Functions agents can call
│   ├── market_tools.py        # yfinance data fetching
│   ├── sentiment_tools.py     # News API calls
│   ├── technical_tools.py     # Technical indicator calculations
│   ├── macro_tools.py         # Macro data fetching
│   └── risk_tools.py          # Risk calculations
│
├── prompts/                   # System prompts for each agent
│   ├── market_agent.txt
│   ├── sentiment_agent.txt
│   ├── macro_agent.txt
│   ├── risk_agent.txt
│   └── report_agent.txt
│
├── database/                  # Persistent storage
│   └── db.py                  # SQLite (dev) → Postgres (prod)
│
├── utils/                     # Shared utilities
│   ├── logger.py              # Logs what each agent does
│   ├── error_handler.py       # Handles API failures gracefully
│   ├── rate_limiter.py        # Prevents API abuse
│   ├── input_validator.py     # Validates all inputs
│   └── audit_log.py           # Compliance audit trail
│
├── outputs/
│   └── reports/               # Generated reports land here
│
├── tests/                     # Agent tests
│   └── test_market_agent.py
│
├── models.py                  # Pydantic data models
├── orchestrator.py            # Coordinates all agents
├── config.py                  # App settings (no secrets here)
├── main.py                    # Entry point
├── .env                       # API keys (never commit this)
├── .gitignore                 # Keeps secrets off GitHub
└── requirements.txt           # All dependencies
```

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Language | Python 3.11 | Industry standard for data work |
| AI Brain | Claude (Anthropic) | Best reasoning for financial analysis |
| Market Data | yfinance | Free, reliable Yahoo Finance data |
| Data Validation | Pydantic | Catches bad data before it hits Claude |
| Database | SQLite → Postgres | Start simple, scale when needed |
| Report Output | HTML / PDF | Advisor-friendly, shareable |

---

## Setup

**1. Clone the repo and navigate to folder**
```bash
git clone <your-repo>
cd financial-agent
```

**2. Create and activate virtual environment**
```bash
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # Mac/Linux
```

**3. Install dependencies**
```bash
pip install -r requirements.txt
```

**4. Set up your environment variables**

Create a `.env` file in the root folder:
```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

Never share this file. Never commit it to GitHub.

**5. Run the first agent**
```bash
python main.py
```

---

## Security Rules

- API keys live in `.env` only — never in code
- `.env` is in `.gitignore` — never touches GitHub
- All inputs are validated before reaching Claude
- All outputs go through human approval before client use
- Full audit log of every analysis run

---

## Current Status

See `PLANNING.md` for full roadmap and build status.

---

## Disclaimer

This system produces research and analysis only. It does not provide financial advice, make trades, or manage money. All outputs require advisor review before use with clients.
