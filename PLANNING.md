# Planning Document — Financial Research Agent System

**Project:** Financial Research Agent System  
**Owner:** Noah  
**Entity:** ANJS (future)  
**Started:** June 2026  
**Target Customer:** Independent RIAs and financial advisors  
**First User:** My bro (financial advisor)  
**Target Price:** $199-499/month  

---

## The Problem We're Solving

Independent financial advisors need professional-grade research but can't afford institutional tools:

```
Bloomberg Terminal    →  $24,000/year    (too expensive)
FactSet              →  enterprise only  (not available)
YCharts              →  no deep research (too shallow)
ChatGPT              →  no real data     (hallucinations)
Manual research      →  hours per stock  (not scalable)
```

**The gap:** An agent-native research system, built specifically for independent advisors, under $500/month, that generates client-ready reports with a human approval layer.

---

## What We're Building

A multi-agent financial research system where:

1. Advisor inputs a ticker or portfolio
2. Specialized agents run in parallel fetching real data
3. Claude reasons over the combined data
4. A clean research report is generated
5. Advisor reviews and approves before anything reaches a client

This is **research and analysis only** — not financial advice, not trade execution.

---

## Architecture Decision Log

Decisions made and why — so future-us remembers.

| Decision | Choice | Why |
|---|---|---|
| AI model | Claude (Anthropic) | Best reasoning, tool use, financial comprehension |
| Data source (v1) | yfinance | Free, reliable, good enough for MVP |
| Data source (v2) | Polygon.io | Real-time, more reliable, $29-200/mo |
| Database (v1) | SQLite | Zero setup, local, fast for dev |
| Database (v2) | Postgres | Production scale, multi-user |
| Validation | Pydantic | Catches bad data before Claude sees it |
| Framework | No framework (v1) | Learn primitives first, avoid abstraction debt |
| Framework (v2) | LangGraph | Orchestration at scale when needed |
| Report format | HTML → PDF | Easy to generate, advisor-friendly |
| Deployment (v1) | Local | Get it working first |
| Deployment (v2) | AWS/GCP | When first paying customer lands |

---

## Build Phases

### Phase 1 — Foundation (Now)
**Goal:** One working agent, end to end  
**Timeline:** This week  
**Price point:** Not charging yet

- [x] Set up project folder structure
- [x] Configure .env and security
- [ x] Build market_data_agent.py
- [x ] Build market_tools.py (yfinance)
- [ x] Build models.py (Pydantic)
- [ x] Build logger.py
- [ x] Build error_handler.py
- [ x] Get first real analysis printing in terminal

**Definition of done:** Type a ticker, get a real Claude-generated analysis back.

### June 2026
- Set up project structure, README/PLANNING docs, environment configured
- Built logger.py, error_handler.py, rate_limiter.py, 
  input_validator.py, audit_log.py, models.py
- Installed dependencies (anthropic, yfinance, pydantic, python-dotenv)

---

### Phase 2 — Multi-Agent Core (Month 1-2)
**Goal:** Full agent pipeline running  
**Timeline:** 4-8 weeks  
**Price point:** Free for your bro (beta testing)

- [x ] sentiment_agent.py + sentiment_tools.py
- [ x] technical_agent.py + technical_tools.py
- [x ] macro_agent.py + macro_tools.py
- [x ] risk_agent.py + risk_tools.py
- [x ] orchestrator.py (coordinates all agents)
- [x ] audit_log.py (compliance trail)
- [x ] database/db.py (SQLite storage)
- [ x] All agents running together on one ticker
  [ x] options_context_agent.py  ← CORE DIFFERENTIATOR
  [x ] options_tools.py
  [ x] prompts/options_agent.txt

**Definition of done:** One command runs all agents and produces a complete research brief.

---

### Phase 3 — Report Generation (Month 2-3)
**Goal:** Advisor-ready output  
**Timeline:** 2-4 weeks  
**Price point:** $199/month (first paying customers)

- [ ] report_agent.py
- [ ] HTML report template
- [ ] PDF export
- [ ] Disclaimer language (legal review)
- [ ] Human approval layer before output
- [ ] Clean advisor-friendly formatting
- [ ] Charts and data visualizations

**Definition of done:** System produces a PDF to user to show a client.

---

### Phase 4 — Product (Month 3-6)
**Goal:** Real product, real revenue  
**Timeline:** 3 months  
**Price point:** $299/month

- [ ] Simple web UI (advisor inputs ticker, gets report)
- [ ] User authentication
- [ ] Report history and storage
- [ ] Scheduled runs (daily portfolio monitoring)
- [ ] Morning briefing email for advisors
- [ ] Move to Postgres
- [ ] Deploy to AWS/GCP
- [ ] 5 paying advisors

**Definition of done:** $1,000 MRR.

---

### Phase 5 — Scale (Month 6-12)
**Goal:** Serious product  
**Timeline:** 6 months  
**Price point:** $399-499/month

- [ ] Portfolio-level analysis (not just single stocks)
- [ ] Watchlist monitoring with alerts
- [ ] Roth conversion planning tools
- [ ] Tax modeling layer
- [ ] Withdrawal sequencing
- [ ] Client-facing report portal
- [ ] White labeling for advisors
- [ ] 50 paying advisors

**Definition of done:** $20,000+ MRR. Now competing with MoneyGuide Pro.

---

## Competitive Landscape

| Tool | Price | Weakness | Our Advantage |
|---|---|---|---|
| Bloomberg Terminal | $24,000/yr | Way too expensive | 50x cheaper |
| Hebbia | Enterprise | Built for Wall Street | Built for independents |
| YCharts | $500+/mo | No deep research, no AI layer | Agent-native, deeper analysis |
| Altitude CRM | $200+/mo | CRM focused, not research | Research first |
| ChatGPT | Free-$20 | No real market data | Live data pipeline |
| MoneyGuide Pro | $1,800/yr | No AI research layer | AI native from day one |

**Our lane:** Agent-native research system for independent advisors. Under $500/month. Human approval before anything reaches clients.

---

## Revenue Model

```
Tier 1 — Starter:     $199/month   → 1 advisor, 50 reports/mo
Tier 2 — Growth:      $299/month   → 1 advisor, unlimited reports
Tier 3 — Pro:         $499/month   → team access, white label reports
```

**Path to $10k MRR:** 34 Starter customers or 20 Growth customers.

---

## Security Rules (Non-Negotiable)

- API keys in .env only — never in code
- .env in .gitignore — never on GitHub
- All data inputs validated via Pydantic before hitting Claude
- All outputs staged for human approval before client use
- Full audit log on every analysis run
- Rate limiting on all API calls
- No financial advice language in any output — research only

---

## Tech Debt to Watch

Things we're doing simply now that will need to be rebuilt later:

| Shortcut Now | Real Solution Later | When to Fix |
|---|---|---|
| yfinance | Polygon.io or paid data | First paying customer |
| SQLite | Postgres | 10+ users |
| Local run | Cloud deployment | First paying customer |
| No auth | Proper user auth | Before any UI launch |
| No framework | LangGraph orchestration | Phase 4 |
| CLI only | Web UI | Phase 4 |

---

## Key Contacts

- **First user/beta tester:** My bro (financial advisor)
- **AI platform:** Anthropic (Claude API)
- **Build partner:** Claude (chat) for architecture + learning

---

## Daily Build Log

Use this section to track what you did each session.

### June 2026
- **[Today]** — Set up project structure, created README and PLANNING docs, environment configured

---

## Notes and Ideas Parking Lot

Random ideas that aren't ready yet — don't lose them.

- Morning briefing email for advisors (like the system in the doc we read)
- Earnings call transcript analyzer
- Competitor monitoring for advisor's client companies
- Portfolio stress test against macro scenarios
- Integration with Redtail or Salesforce CRM (advisor tools)
- White label reports with advisor's branding
- Eventually: mobile app for advisors on the go
