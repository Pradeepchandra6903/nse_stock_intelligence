# NSE Stock Intelligence Platform

Institutional-grade NSE stock scanning, multi-factor scoring, and quant analysis for the Indian equity market.

## Features

- **Universe selection**: Nifty 100, Midcap 150, Smallcap 250, Micro cap
- **8 investment strategies**: Value, Momentum, Growth, Swing, Quality, Dividend, Contrarian, Event-driven
- **Data sources**: Fyers API (OHLCV, quotes), Screener.in (fundamentals), NSE (FII/DII flows)
- **Multi-factor scoring**: Fundamental, technical, and sentiment factors with percentile normalization
- **Outputs**: Ranked shortlist, CSV/PDF export, sector heatmap, regime-based allocation hints
- **FastAPI REST API** + **Typer CLI**
- **Phase 2+**: PostgreSQL/Redis scan persistence, expanded scorecard (momentum, risk, verdict, SMC)
- **Technical**: ADX, Bollinger, VWAP, Supertrend, Ichimoku, Fibonacci, volume profile proxy
- **Macro & sector**: Risk-on/off score, sector relative strength tiers
- **Alerts**: Telegram + SMTP (optional)
- **API**: Backtest from scan, portfolio optimize from scan

## Quick Start

### 1. Install dependencies

```bash
cd "D:\NSE Stock Intelligence"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Fyers API

Copy `.env.example` to `.env` and set:

```
FYERS_APP_ID=your_app_id
FYERS_SECRET_ID=your_secret
FYERS_REDIRECT_URI=https://127.0.0.1:5000/
```

Run OAuth login:

```bash
python scripts/fyers_login.py
```

### 3. Run API server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open http://localhost:8000/docs for Swagger UI.

### 4. Run CLI scan

```bash
python -m app.cli.main scan --universes A --strategies momentum --top-n 10
```

### Example API request

```bash
curl -X POST http://localhost:8000/v1/scan \
  -H "Content-Type: application/json" \
  -d '{"universes":["A"],"strategies":["momentum"],"top_n":10}'

# Retrieve persisted scan
curl http://localhost:8000/v1/scan/{scan_id}

# Portfolio from scan
curl -X POST http://localhost:8000/v1/ml/portfolio/from-scan \
  -H "Content-Type: application/json" \
  -d '{"scan_id":"<uuid>","method":"sector_balanced","top_n":10}'
```

See `IMPLEMENTATION_PLAN.md` for the full roadmap.

## Docker

```bash
docker compose up -d
alembic upgrade head
```

## Project Structure

```
app/
  api/v1/          # FastAPI routes
  cli/             # Typer CLI
  core/            # Orchestrator, models
  engines/         # Scoring, filters, technical, fundamental
  integrations/    # Fyers, Screener, NSE clients
  services/        # Cache, watchlist
  db/              # PostgreSQL models (Phase 2)
  workers/         # Celery tasks
  ml/              # ML scoring, backtest, portfolio optimizer
data/indices/      # Universe constituent CSVs
outputs/           # Scan exports
```

## Disclaimer

This tool generates **signals for further due diligence only** — not investment advice. Screener.in scraping is unofficial; rate-limit requests. Verify all data independently before trading.

## Screener.in Rate Limiting

Default delay: 1.2 seconds between requests. For universes >100 symbols, fundamentals fetch is skipped in sync mode — use async Celery worker or run with smaller universes.

## Tests

```bash
pytest tests/unit -v
```
