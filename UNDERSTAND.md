# NSE Stock Intelligence — Project Reference

> **Purpose of this document:** Use this file as context in new chat sessions so the AI (or any developer) can quickly understand how the project works, where code lives, and what behavior to expect. Last updated: July 2026.

---

## 1. What this project does

**NSE Stock Intelligence** is an institutional-style NSE stock scanner for the Indian equity market. It:

1. Lets the user pick **stock categories** (Large / Mid / Small / Micro cap).
2. Lets the user pick **one or more investment strategies** (value, momentum, growth, swing, etc.).
3. Fetches **price data**, **fundamentals (P&L, balance sheet, cash flow)**, and **market flows**.
4. Runs **multi-factor scoring** (fundamental + technical + sentiment).
5. Returns a **ranked shortlist** with verdicts (BUY / HOLD / SELL / AVOID), entry/stop/targets, sector heatmap, and CSV/PDF exports.

**Important:** All outputs are screening signals for further due diligence — **not investment advice**.

---

## 2. User workflow (two-level input)

### Layer 1 — Stock category (universe)

| Code | Name | CSV file | Approx. count |
|------|------|----------|---------------|
| `A` | Nifty 100 (Large cap) | `data/indices/nifty100.csv` | 100 |
| `B` | Nifty Midcap 150 | `data/indices/nifty_midcap150.csv` | 150 |
| `C` | Nifty Smallcap 250 | `data/indices/nifty_smallcap250.csv` | 250 |
| `D` | Micro cap (beyond Nifty 500) | `data/indices/microcap.csv` | 250 |

User can select **multiple** categories (e.g. `A` + `C`). Duplicates across universes are deduplicated by symbol.

### Layer 2 — Strategies (multi-select)

**Core strategies** (`app/engines/strategy_weights.py`):

| Key | Focus | fund / tech / sent weights |
|-----|-------|---------------------------|
| `value` | Undervalued + strong fundamentals | 60 / 20 / 20 |
| `momentum` | Price & earnings momentum | 25 / 60 / 15 |
| `growth` | GARP | 55 / 25 / 20 |
| `swing` | Short-term price action (5–30 days) | 10 / 80 / 10 |
| `quality` | Durable compounders | 65 / 15 / 20 |
| `dividend` | Sustainable dividend payers | 60 / 20 / 20 |
| `contrarian` | Mean-reversion | 50 / 30 / 20 |
| `event` | Catalyst-driven | 30 / 30 / 40 |

**Extended strategies** (`app/engines/extended_strategies.py`):

`low_volatility`, `alpha_discovery`, `sector_rotation`, `ai_quant_hybrid`, `long_term_compounders`, `intraday_momentum`, `positional_trading`, `multibagger`

When multiple strategies are selected, composite scores are **blended** (equal weight by default, or custom via `strategy_blend`).

### Optional flags

| Field | Default | Meaning |
|-------|---------|---------|
| `top_n` | 15 | Number of ranked stocks returned |
| `deep_fundamentals` | `true` | Fetch Screener.in fundamentals for all symbols (slower for large universes; cached 15 days) |
| `strategy_blend` | `null` | Custom weights per strategy key, e.g. `{"momentum": 60, "value": 40}` |
| `sync_limit` | 150 | Max symbols for synchronous `POST /v1/scan`; larger scans use async |

---

## 3. Architecture overview

```
┌─────────────────────────────────────────────────────────────────┐
│  Entry points                                                    │
│  • Web UI:  GET /  →  app/static/index.html                     │
│  • API:     POST /v1/scan, POST /v1/scan/async                  │
│  • CLI:     python -m app.cli.main scan                         │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│  ScanOrchestrator  (app/core/scan_orchestrator.py)              │
│  Full pipeline: load → fetch → analyze → filter → score → out │
└───────────────────────────┬─────────────────────────────────────┘
                            │
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
   Integrations         Engines              Services
   • FyersClient        • TechnicalEngine    • ScanStore
   • ScreenerClient     • FundamentalEngine  • CacheManager
   • NSEClient          • SentimentEngine    • scan_jobs
                        • ScoringEngine      • notifiers
                        • FilterEngine
                        • OutputEngine
                        • SectorRotationEngine
                        • MacroEngine
                        • SMCEngine / SetupEngine
                        • AlertEngine
                        • MLScoringEngine
```

---

## 4. Scan pipeline (step-by-step)

All logic lives in `ScanOrchestrator.run()` (`app/core/scan_orchestrator.py`).

| Step | What happens | Key file(s) |
|------|--------------|-------------|
| 1 | Load universe CSVs → list of `StockMeta` | `universe_loader.py` |
| 2 | Fetch price (Fyers), quotes (batched), fundamentals (Screener), FII/DII (NSE) | `data_fetcher.py` |
| 3 | Fetch macro snapshot (USD/INR, crude, India VIX proxy via Yahoo) | `macro_engine.py` |
| 4 | Per symbol: compute technicals, SMC, setup, parse fundamentals, sentiment | `technical_engine.py`, `smc_engine.py`, `setup_engine.py`, `fundamental_engine.py`, `sentiment_engine.py` |
| 5 | Hard filters (liquidity, debt, pledging, history, circuit, ban list) | `filter_engine.py` |
| 6 | Multi-factor scoring → composite score per symbol | `scoring_engine.py` |
| 7 | If multiple strategies: blend per-strategy composite scores | `scan_orchestrator.py` |
| 8 | Sector rotation weights → multiply composite by sector tier (0.9–1.1) | `sector_rotation_engine.py` |
| 9 | ML heuristic scores (optional blend in output) | `ml/scoring_model.py` |
| 10 | Build ranked list: thesis, entry/stop/target, verdict | `output_engine.py`, `score_derivation.py` |
| 11 | Sector heatmap, regime detection, CSV/PDF export | `output_engine.py` |
| 12 | Persist scan + optional Telegram alert | `scan_store.py`, `alert_engine.py` |

---

## 5. Data sources

| Source | Used for | Client | Rate limits / notes |
|--------|----------|--------|---------------------|
| **Fyers API v3** | OHLCV history (~2 years), live quotes | `integrations/fyers_client.py` | ~0.4s between requests (throttle); token expires daily — run `scripts/fyers_login.py` |
| **Screener.in** | P&L, balance sheet, cash flow, ratios, shareholding | `integrations/screener_client.py` | 1.2s delay, 1 concurrent request; unofficial scrape; cached 15 days |
| **NSE India** | FII/DII flows (snapshot), ban list stub | `integrations/nse_client.py` | Best-effort; returns zeros on failure |
| **Yahoo Finance** | Macro proxies (USD/INR, crude, VIX) | `macro_engine.py` | No API key |

### Fyers token

- Stored in `data/cache/fyers_token.json` and/or `.env` as `FYERS_ACCESS_TOKEN`.
- JWT expiry is decoded in `FyersClient.token_status()`.
- **Must refresh daily** via `python scripts/fyers_login.py`.

### Fundamentals (`deep_fundamentals`)

- Default **`true`**: Screener fetch runs for all symbols (including mid/small/micro).
- When **`false`**: fundamentals skipped unless already in cache → `fund_score` defaults to neutral **50** for uncached symbols.
- First run on 250 stocks ≈ **5 minutes** (1.2s × 250); repeat scans use cache.

---

## 6. Engines reference

### `TechnicalEngine` (`app/engines/technical_engine.py`)

Computes from daily OHLCV (requires ≥50 bars):

- Returns: `ret_1m`, `ret_6m`, RSI, MACD, EMA 20/50/200, ATR, Bollinger, ADX, Supertrend, Ichimoku, Fibonacci, VWAP, volume trend, breakout, 52w high/low proximity, beta proxy, avg daily value.

**Bug fix applied:** Ichimoku forward-projected rows are stripped so `df.iloc[-1]` is always a real bar (prevents `cmp = NaN`).

### `FundamentalEngine` (`app/engines/fundamental_engine.py`)

Parses Screener raw dict into normalized metrics:

- Ratios: PE, PB, ROE, ROCE, debt/equity, dividend yield, PEG, EV/EBITDA
- From P&L: revenue/PAT/EBITDA CAGRs, margins, interest coverage
- From balance sheet: debt, net worth, working capital
- From cash flow: OCF, FCF, earnings quality, negative OCF years

### `SentimentEngine` (`app/engines/sentiment_engine.py`)

Builds sentiment inputs:

- Market-level FII/DII flows (same value applied to all symbols)
- `analyst_score` proxy from ROE + PAT CAGR
- `insider_buying` proxy from volume trend + 1M return
- `beta` wired from technical engine

**Known gap:** `oi_change` and `news_sentiment` are not populated (score as neutral).

### `ScoringEngine` (`app/engines/scoring_engine.py`)

- **19 fundamental factors**, **9 technical factors**, **7 sentiment factors**
- Each factor scored via percentile rank within the scanned universe (0–100)
- Missing factors default to **50** (neutral)
- Strategy-specific curves for RSI, ATR, beta
- Composite = weighted blend of `fund_score`, `tech_score`, `sent_score` per strategy weights

### `FilterEngine` (`app/engines/filter_engine.py`)

Hard exclusions before scoring:

| Reason | Condition |
|--------|-----------|
| `regulatory_ban` | Symbol in NSE ban list |
| `data_incomplete` | Missing data > 20% (`max_missing_pct`) |
| `high_pledging` | Promoter pledging > 60% |
| `high_debt` | D/E > 3 (8 for BFSI/NBFC) |
| `negative_ocf_3y` | OCF negative 3+ of last 3 years |
| `negative_pat` | PAT CAGR < -50% (allowed if `contrarian` strategy) |
| `low_liquidity` | Avg daily value < ₹1 Cr (`min_daily_value_inr`) |
| `insufficient_history` | < ~60% of 3 years of daily bars |
| `circuit_hit` | |change_pct| ≥ 19.5% |

### `OutputEngine` (`app/engines/output_engine.py`)

- Builds `RankedStock` list with thesis bullets, risks, catalysts, warnings
- Entry zone = support ± 0.5×ATR; stop = entry_low − 1.5×ATR; targets from resistance / 2×ATR
- **Verdict** via scan-relative percentile (see §7)
- Exports CSV to `outputs/ranked_stocks_{date}_{strategy}.csv`
- Exports PDF to `outputs/summary_report_{date}.pdf`
- Logs run to `outputs/scan_runs.log`

### `SMCEngine` + `SetupEngine`

- SMC: order blocks, BOS/CHOCH, liquidity sweep heuristics → `smc_score`, signals
- Setup labels: `breakout`, `squeeze`, `pullback`, `reversal`, `momentum_continuation`, `consolidation`, `high_volatility`

### `SectorRotationEngine`

- Ranks sectors by avg 6M return + ROE → tiers: `strongest` / `neutral` / `weakest`
- Scoring multiplier: strongest ×1.1, weakest ×0.9

### `MacroEngine`

- Risk-on score 0–100 from USD/INR, crude, VIX changes
- Labels: `risk_on` (≥60), `neutral`, `risk_off` (≤40)

---

## 7. Verdict logic (BUY / HOLD / SELL / AVOID)

Defined in `app/engines/score_derivation.py` → `verdict()`.

**Scan-relative model** (used in production when percentile is passed from `OutputEngine`):

| Verdict | Conditions |
|---------|------------|
| **AVOID** | High promoter pledging warning |
| **BUY** | Composite percentile ≥ 80 **and** risk < 62 **and** composite ≥ 52 |
| **SELL** | Risk > 78 **or** composite percentile ≤ 25 **or** composite < 42 |
| **HOLD** | Everything else |

Percentile = where the stock's composite score ranks within the **full scored universe** of that scan (not just top N).

**Why this exists:** Absolute threshold `composite >= 75` for BUY never fired because blended scores realistically peak around 60–65.

---

## 8. API endpoints

Base URL: `http://localhost:8000`

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Web UI (SPA) |
| GET | `/health` | Health check |
| GET | `/docs` | Swagger UI |
| GET | `/v1/universes` | List categories + stock counts |
| GET | `/v1/strategies` | List all strategies + weights |
| POST | `/v1/scan` | Sync scan (≤ `sync_limit` symbols) |
| POST | `/v1/scan/async` | Async scan (returns `job_id`) |
| GET | `/v1/scan/{scan_id}` | Retrieve persisted scan |
| GET | `/v1/scan/{scan_id}/download/csv` | Download CSV export |
| GET | `/v1/scan/{scan_id}/download/pdf` | Download PDF export |
| GET | `/v1/jobs/{job_id}` | Poll async job status |
| POST | `/v1/ml/portfolio/from-scan` | Portfolio weights from scan |
| POST | `/v1/backtest/...` | Backtest from scan (stub) |
| POST | `/v1/watchlist/...` | Push to Fyers watchlist |

### Example scan request

```json
POST /v1/scan/async
{
  "universes": ["C"],
  "strategies": ["momentum", "value"],
  "top_n": 15,
  "deep_fundamentals": true,
  "strategy_blend": null
}
```

Poll: `GET /v1/jobs/{job_id}` until `status: "done"`.

---

## 9. Web UI

**File:** `app/static/index.html`  
**Served at:** `GET /` (via `app/main.py`)

Features:

- Step 1: Multi-select stock categories (checkboxes with counts)
- Step 2: Multi-select strategies + optional custom weight sliders
- Deep fundamentals toggle (default ON)
- Top N input
- Scan button → async job + polling spinner
- Results: regime banner, stats, ranked table (2-decimal scores), sector heatmap, CSV/PDF download links

Uses relative API paths (`/v1/...`) — same origin as FastAPI server.

---

## 10. CLI

```bash
python -m app.cli.main scan --universes A,C --strategies momentum,value --top-n 15
python -m app.cli.main universes
python -m app.cli.main scan --json   # full JSON output
```

---

## 11. Project structure

```
NSE Stock Intelligence/
├── app/
│   ├── main.py                 # FastAPI entry, serves UI at /
│   ├── config.py               # Settings from .env
│   ├── utils.py                # to_fyers_symbol, percentile_score, etc.
│   ├── api/v1/                 # REST routes
│   │   ├── scan.py
│   │   ├── universe.py
│   │   ├── strategies.py
│   │   ├── jobs.py
│   │   ├── ml.py
│   │   ├── backtest.py
│   │   ├── watchlist.py
│   │   └── alerts.py
│   ├── cli/main.py             # Typer CLI
│   ├── core/
│   │   ├── scan_orchestrator.py
│   │   ├── models/scan.py      # Pydantic request/response models
│   │   └── exceptions.py
│   ├── engines/                # All analysis logic
│   │   ├── data_fetcher.py
│   │   ├── universe_loader.py
│   │   ├── technical_engine.py
│   │   ├── fundamental_engine.py
│   │   ├── sentiment_engine.py
│   │   ├── scoring_engine.py
│   │   ├── filter_engine.py
│   │   ├── output_engine.py
│   │   ├── score_derivation.py
│   │   ├── sector_rotation_engine.py
│   │   ├── macro_engine.py
│   │   ├── smc_engine.py
│   │   ├── setup_engine.py
│   │   ├── alert_engine.py
│   │   ├── strategy_weights.py
│   │   └── extended_strategies.py
│   ├── integrations/
│   │   ├── fyers_client.py
│   │   ├── screener_client.py
│   │   └── nse_client.py
│   ├── services/
│   │   ├── scan_store.py       # Memory + Redis + PostgreSQL
│   │   ├── scan_jobs.py        # Async job queue (local or Celery)
│   │   ├── cache_manager.py
│   │   ├── redis_cache.py
│   │   └── notifiers.py        # Telegram + SMTP
│   ├── ml/
│   │   ├── feature_builder.py
│   │   ├── scoring_model.py
│   │   └── portfolio_optimizer.py
│   ├── db/                     # PostgreSQL models + Alembic
│   └── workers/                # Celery tasks
├── data/
│   ├── indices/                # Universe CSVs (symbol, name, sector)
│   └── cache/                  # Price parquet, fundamentals JSON, fyers_token
├── outputs/                    # CSV, PDF, scan_runs.log
├── scripts/
│   ├── fyers_login.py          # OAuth token refresh
│   └── refresh_index_constituents.py
├── tests/unit/
├── alembic/
├── docker-compose.yml
├── requirements.txt
├── README.md
├── IMPLEMENTATION_PLAN.md      # Roadmap
└── UNDERSTAND.md               # This file
```

---

## 12. Configuration (`.env`)

| Variable | Purpose |
|----------|---------|
| `FYERS_APP_ID`, `FYERS_SECRET_ID`, `FYERS_REDIRECT_URI` | Fyers OAuth app |
| `FYERS_ACCESS_TOKEN` | Daily access token |
| `SCREENER_DELAY_SECONDS` | Default 1.2 |
| `FYERS_CONCURRENCY` | Parallel Fyers history fetches (default 5) |
| `PRICE_TTL_HOURS` | Price cache TTL (24h) |
| `FUNDAMENTALS_TTL_DAYS` | Fundamentals cache TTL (15d) |
| `MIN_DAILY_VALUE_INR` | Liquidity filter (₹1 Cr default) |
| `MIN_LISTING_YEARS` | History filter (3 years) |
| `MAX_MISSING_PCT` | Data completeness threshold (0.20) |
| `DATABASE_URL` | PostgreSQL (optional) |
| `REDIS_URL` | Redis cache (optional) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Scan alerts |
| `ALERTS_ON_SCAN` | `true` to send Telegram after each scan |

---

## 13. Persistence & async jobs

### ScanStore (3-tier fallback)

1. **In-memory** dict (always; lost on restart)
2. **Redis** (optional; 7-day TTL)
3. **PostgreSQL** (optional; via Alembic migrations)

If Redis/Postgres unavailable, scans still work — stored in memory only.

### Async scans

- `POST /v1/scan/async` → tries **Celery** first, falls back to **in-process** `asyncio.create_task`
- Poll `GET /v1/jobs/{job_id}` for `pending` → `running` → `done` / `failed`
- UI polls every 2 seconds

---

## 14. Caching

| Data | Location | TTL |
|------|----------|-----|
| Price OHLCV | `data/cache/{symbol}_price.parquet` | 24 hours |
| Fundamentals | `data/cache/fundamentals/{SYMBOL}.json` | 15 days |
| Fyers token | `data/cache/fyers_token.json` | Until expiry (~24h) |

---

## 15. Alerts (Telegram)

When `ALERTS_ON_SCAN=true`, after each scan:

```
NSE Scan b54564e9
Universe: ['A'] | Strategies: ['momentum', 'value']
Regime: bull | Scored: 84
Macro risk-on: 96.88 (risk_on)
#1 VEDL score=61.62 BUY setup=momentum_continuation
...
Sector leaders: Metals & Mining, Chemicals
```

Scores formatted to **2 decimal places** in `alert_engine.py`.

---

## 16. How to run

### Local (recommended for development)

```bash
cd "D:\NSE Stock Intelligence"
pip install -r requirements.txt

# 1. Copy and fill .env
copy .env.example .env

# 2. Refresh Fyers token (daily)
python scripts/fyers_login.py

# 3. Optional: Postgres + Redis
docker compose up -d postgres redis
alembic upgrade head

# 4. Start server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 5. Open browser
# http://127.0.0.1:8000/
```

### Docker (full stack)

```bash
docker compose up -d
alembic upgrade head
# API at http://localhost:8000
# Celery worker runs scans in background
```

### Tests

```bash
pytest tests/unit -v
```

---

## 17. Key output fields (`RankedStock`)

| Field | Meaning |
|-------|---------|
| `composite_score` | Blended fund + tech + sent (0–100) |
| `fund_score` | Fundamental pillar score |
| `tech_score` | Technical pillar score |
| `sent_score` | Sentiment pillar score |
| `momentum_score` | Derived momentum (price + earnings) |
| `risk_score` | Higher = riskier |
| `swing_probability` | Swing setup probability |
| `multibagger_probability` | Growth/multibagger heuristic |
| `verdict` | BUY / HOLD / SELL / AVOID |
| `setup_label` | breakout, pullback, squeeze, etc. |
| `entry_zone` | Suggested entry range (Rs.) |
| `stop_loss`, `target_1`, `target_2` | Risk management levels |
| `thesis`, `risks`, `catalysts`, `warnings` | Text bullets |
| `factor_breakdown` | Per-factor sub-scores |

---

## 18. Known limitations & gotchas

### Operational

| Issue | Cause | Fix |
|-------|-------|-----|
| Scan returns 0 ranked stocks | Expired Fyers token | `python scripts/fyers_login.py` |
| "request limit reached" from Fyers | Too many API calls too fast | Rate limiter in place; use cached prices; reduce universe |
| `FUND = 50` for all stocks | `deep_fundamentals=false` or no cache yet | Enable deep fundamentals; wait for first Screener fetch |
| Scan crash `"None of ['symbol']"` | Fixed — was empty blend on large universe | Ensure latest code |
| Port 8000 "access forbidden" | Another process holds port | Kill old uvicorn or use different port |
| Redis/PostgreSQL warnings | Services not running | Optional — in-memory fallback works |
| Celery "unregistered task" | Worker not restarted after code change | Restart celery worker |

### Data quality

- **Screener.in** is unofficial scraping — some symbols fail (404, rate limit); those symbols get neutral fund scores.
- **FII/DII "30d"** keys are actually a single NSE snapshot, not a true 30-day aggregate — all symbols share the same flow values for sentiment ranking.
- **Sentiment factors** `oi_change` and `news_sentiment` are not populated (always neutral).
- Some universe symbols may not exist on Fyers (e.g. `ENRIN`, `TMCV`, `TMPV`) — mapping issues in index CSVs.
- **Symbol slug map** in Screener: `M&M` → `MM`, etc. (`SYMBOL_SLUG_MAP` in `screener_client.py`).

### Scoring behavior

- Missing factor values score as **50** (neutral) — can mask data gaps.
- Composite scores typically range **45–65**, not 0–100 uniformly.
- Verdict is **relative to the scan universe** — BUY means "best in this scan", not absolute quality.
- Sector rotation multiplier can reorder ranks after initial scoring.

---

## 19. Recent fixes (June 2026 session)

These were applied during development — reference if behavior seems wrong on old deployments:

1. **Fyers rate limiting** — shared 0.4s throttle + exponential backoff on rate-limit errors.
2. **Batched quotes** — one Fyers quotes call per 50 symbols instead of per-symbol.
3. **Token expiry detection** — JWT decode; early fail with clear message.
4. **Technical `cmp = NaN` bug** — Ichimoku forward rows stripped from dataframe.
5. **Large universe crash** — multi-strategy blend guards empty DataFrame.
6. **Large universe all excluded** — `screener_skipped` no longer counts missing fundamentals as incomplete.
7. **`deep_fundamentals` flag** — default true; UI toggle added.
8. **Verdict calibration** — scan-relative BUY/HOLD/SELL instead of unreachable absolute threshold.
9. **Telegram rounding** — scores to 2 decimal places.
10. **Web UI** — full SPA at `/` with async scan polling.
11. **CSV/PDF download** — `GET /v1/scan/{id}/download/{csv|pdf}`.
12. **Sentiment beta** — wired from technical engine.
13. **`_ratio()` PEG guard** — prevents PE matching PEG ratio key.
14. **Sector rotation stock count** — fixed fake `[0]` fallback.

---

## 20. Extending the project

| Task | Where to change |
|------|-----------------|
| Add new strategy | `strategy_weights.py` or `extended_strategies.py` |
| Add universe | New CSV in `data/indices/` + entry in `UNIVERSES` dict |
| Add scoring factor | `FUND_FACTORS` / `TECH_FACTORS` / `SENT_FACTORS` in `scoring_engine.py` + ensure engine produces the key |
| Change filter rules | `filter_engine.py` |
| Change verdict thresholds | `score_derivation.py` → `verdict()` |
| Add UI field | `app/static/index.html` + `ScanRequest` model |
| Fix symbol mapping | `SYMBOL_SLUG_MAP` in `screener_client.py` or index CSV |

---

## 21. Quick reference for new chats

When starting a new AI chat about this project, paste or attach:

```
Project: NSE Stock Intelligence (D:\NSE Stock Intelligence)
Read UNDERSTAND.md for full context.

Stack: Python 3.12, FastAPI, pandas, Fyers API, Screener.in scrape, Typer CLI, SPA at /
Entry: ScanOrchestrator.run() in app/core/scan_orchestrator.py
User input: universes A/B/C/D + multi strategy + deep_fundamentals flag
Output: ranked stocks with BUY/HOLD/SELL verdict, CSV/PDF, sector heatmap
Daily: refresh Fyers token via scripts/fyers_login.py
```

---

## 22. Disclaimer

This platform generates **screening signals for further due diligence only** — not investment advice. Screener.in data is unofficial. Verify all data independently before trading. Past performance does not guarantee future returns.
