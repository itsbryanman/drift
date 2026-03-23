# Drift — Polymarket Alpha Engine

> AI probability modeling + on-chain smart-money tracking to surface mispriced prediction markets.

**Hackathon**: Orderflow 001
**Track**: AI-Augmented Systems / On-Chain Intelligence / Quantitative Trading
**Author**: itsbryanman
**Live Demo**: https://thecorneroftheweb.com/drift

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        DATA LAYER                                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  Gamma API   │  │  CLOB API    │  │   Data API           │  │
│  │  (Markets)   │  │  (Pricing)   │  │   (Wallets/Trades)   │  │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │
│         └─────────────────┼─────────────────────┘              │
│                           │                                     │
├───────────────────────────┼─────────────────────────────────────┤
│                   INTELLIGENCE LAYER                             │
│  ┌────────────────────┐   │   ┌────────────────────────────┐   │
│  │  AI Probability     │   │   │  Smart Money Flow          │   │
│  │  Engine (Claude)    │   │   │  Tracker (Leaderboard)     │   │
│  │                     │   │   │                            │   │
│  │  • Independent      │   │   │  • Top wallet discovery    │   │
│  │    prob estimation  │   │   │  • Win rate computation    │   │
│  │  • No anchoring     │   │   │  • Position aggregation    │   │
│  │  • Mispricing score │   │   │  • Flow conviction score   │   │
│  └─────────┬──────────┘   │   └──────────────┬─────────────┘   │
│            └──────────────┼──────────────────┘                  │
│                           │                                     │
├───────────────────────────┼─────────────────────────────────────┤
│                    SIGNAL FUSION                                 │
│                           │                                     │
│  ┌────────────────────────┴────────────────────────────────┐   │
│  │  Convergence Filter                                      │   │
│  │  AI mispricing ≥ 8% AND flow conviction ≥ 60%           │   │
│  │  BOTH must agree on direction → HIGH CONVICTION SIGNAL   │   │
│  └────────────────────────┬────────────────────────────────┘   │
│                           │                                     │
│  ┌────────────────────────┴────────────────────────────────┐   │
│  │  Kelly Criterion Sizing (Fractional, 25%)                │   │
│  │  Max position: 15% of bankroll per market                │   │
│  └────────────────────────┬────────────────────────────────┘   │
│                           │                                     │
├───────────────────────────┼─────────────────────────────────────┤
│                        OUTPUT                                    │
│  ┌──────────┐  ┌──────────┴──┐  ┌────────────────────┐        │
│  │ Dashboard │  │  Backtest   │  │  Signal API        │        │
│  │ (React)   │  │  Report     │  │  (FastAPI)         │        │
│  └──────────┘  └─────────────┘  └────────────────────┘        │
└─────────────────────────────────────────────────────────────────┘
```

## How It Works

### Layer 1: AI Probability Engine
- For each market, Claude independently estimates the event probability
- The AI does **not** see current market odds to avoid anchoring bias
- Compares AI estimate vs market odds to compute a signed mispricing score
- Uses calibrated probabilistic reasoning with step-by-step analysis

### Layer 2: Smart Money Flow Intelligence
- Identifies top-performing wallets from the Polymarket leaderboard (top 50 by profit)
- Computes per-wallet accuracy: profitable resolved positions / total resolved positions
- Filters to qualified "smart money": 60%+ win rate, 20+ markets traded
- For each active market, tallies smart money positions weighted by size and accuracy
- Produces a flow conviction score (0-1) indicating smart money consensus

### Layer 3: Signal Fusion
- A signal fires **only** when both sources converge:
  - AI mispricing ≥ 8% (AI thinks the market is meaningfully wrong)
  - Smart money flow conviction ≥ 60% (accurate wallets are clustering)
  - Both point the **same direction** (YES or NO)
- Kelly criterion sizing for risk-adjusted position allocation (25% fractional Kelly, capped at 15%)
- The convergence filter means fewer signals but higher conviction

## Edge Hypothesis

Markets are efficient on average, but temporarily inefficient around:
- **Breaking news / event developments** — AI can process and reason faster than crowds update prices
- **Low-liquidity markets** — Smart money arrives and positions before the crowd adjusts
- **Complex multi-factor events** — AI systematic reasoning vs crowd heuristic shortcuts

Drift's convergence requirement generates **fewer signals** with **higher conviction** — the filtering IS the edge.

## Backtest Results

The current backtest is a **heuristic AI-only baseline** over 554 resolved Polymarket markets already stored in the local DB.
It uses a `0.50` pre-resolution entry price for every market as an uninformative prior baseline, then fires a signal whenever the local heuristic estimate differs from that baseline by at least 8%.
This offline baseline does **not** use live Claude/Gemini inference or smart-money confirmation.
In production, Drift adds those layers on top of the baseline to improve selectivity and conviction.

| Metric | Value |
|--------|-------|
| Markets Analyzed | 554 |
| Signals Generated | 129 |
| Hit Rate | 46.5% |
| Total PnL | -$2,293.40 |
| ROI | -22.93% |
| Sharpe Ratio | -0.97 |
| Max Drawdown | 27.87% |

The backtest should be read as an honest baseline stress test for the architecture, not the final production strategy.
The live strategy is stricter: it adds real AI probability estimation and smart-money flow confirmation before taking a trade.

## Tech Stack

- **Python 3**, FastAPI, httpx, SQLite
- **Claude / Gemini / local heuristic fallback** for probability estimation
- **Polymarket** Gamma, CLOB, and Data APIs (all public, no auth required)
- **React** dashboard (single-file, CDN imports)
- **SQLite** for local data persistence
- **Pandas / NumPy** for backtest computations

## Quick Start

```bash
git clone https://github.com/itsbryanman/drift.git
cd drift
pip install --break-system-packages -r requirements.txt
cp .env.example .env
# Add your ANTHROPIC_API_KEY to .env

# Seed data (fetches markets + identifies smart money)
python3 scripts/seed_data.py

# Run AI-only backtest baseline on resolved markets
python3 scripts/run_backtest.py 554
python3 scripts/export_dashboard_data.py

# Run live signal generation + dashboard
python3 scripts/run_live.py
# Open http://localhost:8000
```

## Project Structure

```
drift/
├── config.py                    # Central configuration
├── db/
│   ├── schema.sql               # SQLite schema
│   └── database.py              # Database helpers
├── data/
│   ├── markets.py               # Gamma API — market discovery
│   ├── orderbook.py             # CLOB API — pricing
│   └── wallets.py               # Data API — leaderboard, positions, trades
├── intelligence/
│   ├── smart_money.py           # Smart money identification + flow scoring
│   └── ai_probability.py        # Claude probability estimation engine
├── engine/
│   ├── signals.py               # Signal fusion (AI + flow convergence)
│   ├── kelly.py                 # Kelly criterion position sizing
│   └── backtest.py              # Backtesting engine
├── api/
│   └── server.py                # FastAPI server
├── dashboard/
│   └── index.html               # React dashboard (single file)
├── scripts/
│   ├── seed_data.py             # Data seeding
│   ├── run_backtest.py          # Backtest runner
│   ├── export_dashboard_data.py # Static dashboard export
│   └── run_live.py              # Live signal generation
└── results/
    └── backtest_report.json     # Generated backtest output
```

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard UI |
| `GET /api/signals` | Current trading signals |
| `GET /api/backtest/summary` | Backtest summary metrics |
| `GET /api/backtest/results` | Full backtest trade log |
| `GET /api/wallets` | Tracked smart money wallets |
| `GET /api/markets/active` | Active markets being monitored |
| `GET /api/health` | Health check |

## Submission

- **Hackathon**: Orderflow 001
- **Track**: AI-Augmented Systems / On-Chain Intelligence / Quantitative Trading
- **Author**: itsbryanman
