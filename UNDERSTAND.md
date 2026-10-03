# NSE Stock Intelligence — Project Understanding

> **Give this file to a new AI chat.** It is the handoff document for this repo.
> Path: `D:\NSE Stock Intelligence\UNDERSTAND.md`
> Last updated: **3 October 2026**

## How to use this file

1. At the start of a new chat, attach or paste this file. Treat it as the current source of truth for architecture and behavior.
2. After any change that alters behavior, data shape, an endpoint, a CLI command, a filter, a score, or a file’s responsibility, **update this file in the same session** before you stop.
3. Update the section that changed, add one line to **Changelog**, and set **Last updated** to today’s date.
4. Do not describe planned work as if it already exists. If something is stubbed or unused, say so.

### Working rules already in this repo

- TDD: failing test first, then the smallest code that makes it pass, then refactor. One logical change per step. Stop and ask before the next step.
- Python 3.11+, FastAPI, Pydantic v2, full type hints, `from __future__ import annotations` on new modules.
- Layers: API routes stay thin (`app/api/v1/`). Orchestration lives in `app/core/` and `app/services/`. External I/O lives in `app/integrations/`. Scoring and filters in `app/engines/` stay free of HTTP and database calls.
- Do not invent scoring weights, thresholds, or field names. Ask when a spec is missing.

**Outputs are screening signals for further due diligence. They are not investment advice.**

---

## 1. What this project does

Institutional-style scanner for Indian equities (NSE). Three separate user flows:

| Flow | Entry | What it returns |
|------|--------|-----------------|
| **Multi-factor scan** | Web UI, `POST /v1/scan`, CLI `scan` | Ranked shortlist with fund / tech / sentiment scores, verdict, entry/stop/targets, sector heatmap, CSV + PDF |
| **Deep-value screen** | CLI `deep_value` only | Pass / fail on five fundamental criteria. CSV under `outputs/`. No REST endpoint and no web UI yet |
| **Institutional scanner presets** | Web UI (second section), `POST /v1/institutional-screen`, CLI `institutional-screen` | Three presets (`quality_accumulation`, `garp`, `institutional_accumulation`): conservative safety gates, then sector-relative ranking of the survivors. Every row carries raw values, gate verdicts, waived gates, missing fields, data vintage. CSV under `outputs/`. See §7A |

Stack: Python 3.12 in local use (requires `>=3.11`), FastAPI, Typer, pandas, Fyers API v3, unofficial Screener.in scrape, optional PostgreSQL + Redis + Celery.

---

## 2. User inputs

### Universes (multi-select, deduped by symbol)

Defined in `app/engines/strategy_weights.py` → `UNIVERSES`. Loaded by `app/engines/universe_loader.py`.

| Code | Name | CSV |
|------|------|-----|
| `A` | Nifty 100 | `data/indices/nifty100.csv` |
| `B` | Nifty Midcap 150 | `data/indices/nifty_midcap150.csv` |
| `C` | Nifty Smallcap 250 | `data/indices/nifty_smallcap250.csv` |
| `D` | Micro cap (beyond Nifty 500) | `data/indices/microcap.csv` |

CSV columns required: `symbol`, `name`, `sector`.

### Strategies (multi-select)

Core weights are fund / tech / sentiment. File: `app/engines/strategy_weights.py`.

| Key | fund | tech | sent |
|-----|------|------|------|
| `value` | 0.60 | 0.20 | 0.20 |
| `momentum` | 0.25 | 0.60 | 0.15 |
| `growth` | 0.55 | 0.25 | 0.20 |
| `swing` | 0.10 | 0.80 | 0.10 |
| `quality` | 0.65 | 0.15 | 0.20 |
| `dividend` | 0.60 | 0.20 | 0.20 |
| `contrarian` | 0.50 | 0.30 | 0.20 |
| `event` | 0.30 | 0.30 | 0.40 |

Extended presets in `app/engines/extended_strategies.py` (same pipeline, different weights):

`low_volatility`, `alpha_discovery`, `sector_rotation`, `ai_quant_hybrid`, `long_term_compounders`, `intraday_momentum`, `positional_trading`, `multibagger`.

When more than one strategy is selected, `ScanOrchestrator` scores each strategy and **averages the composite scores**. `strategy_blend` on `ScanRequest` is passed into `ScoringEngine` for custom pillar weights via `blend_strategy_weights()`.

### Scan request flags (`app/core/models/scan.py` → `ScanRequest`)

| Field | Default | Meaning |
|-------|---------|---------|
| `top_n` | 15 | Rows in the ranked list (1–100) |
| `deep_fundamentals` | `true` | Fetch Screener for symbols that are not already cached |
| `strategy_blend` | `null` | Custom weights per strategy key |
| `sync_limit` | 150 | `POST /v1/scan` rejects larger universes; use `POST /v1/scan/async` |
| `custom_strategy_weights` | `null` | Present on the model; not the main blend path |

---

## 3. Architecture

```
Web UI  GET /          app/static/index.html
API     /v1/...        app/api/v1/
CLI     python -m app.cli.main
              │
              ├─ ScanOrchestrator.run()          app/core/scan_orchestrator.py
              │     universe → fetch → analyze → filter → score → output → persist
              │
              ├─ DeepValueScreenRunner.run()     app/services/deep_value_runner.py
              │     universe → 5y price + Screener + PE chart → screen_stock()
              │
              └─ InstitutionalScreenRunner.run() app/services/institutional_screen_runner.py
                    universe → cached price + cached Screener → run_preset()
```

| Layer | Where | Rule |
|-------|--------|------|
| HTTP | `app/api/v1/`, `app/main.py` | Validate, call orchestrator, return models |
| Pipeline | `app/core/scan_orchestrator.py`, `app/services/` | Sequence the steps |
| Pure logic | `app/engines/` | No network, no DB |
| External I/O | `app/integrations/` | Fyers, Screener, NSE only |
| Cache | `app/services/cache_manager.py` | SQLite TTL index + parquet/JSON blobs |

---

## 4. Multi-factor scan pipeline

All of this is `ScanOrchestrator.run()`.

| Step | What | File |
|------|------|------|
| 1 | Load universe CSVs into `StockMeta` | `universe_loader.py` |
| 2 | One NSE market snapshot (cached 20 hours), then Fyers quotes in batches of 50; per symbol price history (default **730 days**) and Screener fundamentals | `data_fetcher.py`, `nse_client.py`, `fyers_client.py`, `screener_client.py` |
| 3 | FII/DII nets from that snapshot (one market-level dict for every symbol) | `nse_snapshot.py` |
| 4 | Macro snapshot: USD/INR and crude from Yahoo; India VIX from the NSE snapshot when present, else Yahoo | `macro_engine.py` |
| 5 | Per symbol: technicals, SMC, setup label, parsed fundamentals, sentiment | `technical_engine.py`, `smc_engine.py`, `setup_engine.py`, `fundamental_engine.py`, `sentiment_engine.py` |
| 6 | Hard filters | `filter_engine.py` |
| 7 | Percentile scores inside this universe, then strategy blend | `scoring_engine.py` |
| 8 | Sector tier multiplier 0.9–1.1, then re-rank | `sector_rotation_engine.py` |
| 9 | ML heuristic scores (optional blend into output fields) | `ml/scoring_model.py`, `ml/feature_builder.py` |
| 10 | Ranked rows, thesis, entry/stop/targets, verdict | `output_engine.py`, `score_derivation.py` |
| 11 | CSV, PDF, `outputs/scan_runs.log` | `output_engine.py` |
| 12 | Save scan; optional Telegram if `ALERTS_ON_SCAN=true` | `scan_store.py`, `alert_engine.py` |

Sync scans above `sync_limit` symbols return HTTP 400 and must use async. Async tries Celery, then an in-process task. Poll `GET /v1/jobs/{job_id}`.

### Price history length matters

- Normal scan: `FyersClient.get_history()` default **730 days**, cached 24 hours.
- Deep-value screen needs about **5 years**. If the cached price span is under **1600 days**, the deep-value runner refetches **1825 days** and overwrites the price cache.
- Fyers daily history is requested in chunks of at most 365 days.

---

## 5. Data sources

| Source | Used for | Client | Notes |
|--------|----------|--------|-------|
| Fyers API v3 | OHLCV, quotes, watchlist push | `integrations/fyers_client.py` | Shared throttle; token expires daily |
| Screener.in | Fundamentals page + PE chart API | `integrations/screener_client.py` | Unofficial. 1.2s delay, 1 concurrent request. Failed symbols cached 1 hour in memory |
| NSE via nselib 2.5.1 | One daily market snapshot: delivery, F&O ban, bulk/block, stock-future OI change, participant OI, short selling, India VIX, corporate actions, result filings, latest FII/DII | `integrations/nse_client.py`, parsers in `integrations/nse_snapshot.py` | Unofficial. One download per day, cached 20 hours under symbol `MARKET`. A failed download keeps the previous file (`fresh=false`) and does not write an empty file over it |
| Yahoo-style proxies | USD/INR, crude, VIX fallback | `macro_engine.py` | No API key. India VIX uses the NSE series when the snapshot has a 1-month change |

### Fyers token

Stored in `data/cache/fyers_token.json` and/or `FYERS_ACCESS_TOKEN`. Refresh daily:

```bash
python scripts/fyers_login.py
```

`FyersClient.token_status()` decodes JWT expiry. Expired token → empty prices → scans with no ranked rows.

### NSE snapshot (`NSEClient.get_market_snapshot`)

One market-wide download, not one call per symbol. `nselib` is synchronous and runs in an executor. Parsers never import it. Cache: `data/cache/nse_snapshot/MARKET.json`, TTL 20 hours.

If today's cash bhavcopy is missing, the client walks back up to 5 calendar days. A file that fails on its own (actions, filings, deals) is dropped; the rest of the snapshot is still saved. Result filings call `financial_results_for_equity`, which downloads XBRL and can be slow or empty when NSE rejects a file. That does not block delivery or the ban list.

Joined by symbol:

- `delivery_pct` / `delivery_qty` from the EQ series of the cash bhavcopy (`DELIV_PER`, `DELIV_QTY`)
- `ban_symbols` from the F&O ban-period list. An empty snapshot leaves the ban set empty, so an outage does not ban every name
- `oi_change_pct`: nearest open stock future (`FUTSTK` or UDiFF `STF`), `(oi_today - oi_prior) / oi_prior * 100`, same expiry on the previous session. No future, or prior OI of 0: field absent. This is raw open-interest change. It does not separate long buildup from short buildup
- `bulk_net_shares` / `block_net_shares`: buy quantity minus sell quantity over `1W`. No deals means absent, not zero
- `short_sell_qty` for `1D`
- `participant_oi`: FII, DII, Pro, Client net (long minus short contracts). Market-level, on the macro snapshot, not copied onto each stock as that stock's flow
- `india_vix` and `india_vix_change_pct` from the 1-month VIX series
- `corporate_actions` and `result_filings` over `1M`, shown on the ranked row and in catalysts
- Latest FII/DII net is stored in the existing `fii_net_30d` / `dii_net_30d` keys. Those names are a misnomer: the published file is the latest session, not a 30-day sum, and the same number is applied to every symbol so it does not change rank order inside one scan

### Screener fetch order (`ScreenerClient.fetch_fundamentals`)

1. `GET https://www.screener.in/company/{slug}/consolidated/`
2. On **404**, fall back to the standalone URL `.../company/{slug}/`
3. Parse the HTML.
4. If the consolidated parse has financial sections but **no year columns** (`needs_standalone_layer`), fetch the standalone page and replace the parse only when standalone actually has year columns (`apply_standalone_layer`). A good consolidated parse is left alone.

Slug overrides today (`SYMBOL_SLUG_MAP`): `L&TFH` → `LTFH`, `HEG` → `HEGAM`.

### What one fundamentals payload contains

```text
symbol, name, sector,
ratios,                  # top ratios + extended ratio layer
shareholding,            # latest promoter / pledge style fields
shareholding_history,    # quarterly rows used by the deep-value screen
company_id,              # data-company-id, used for the PE chart
pnl, balance_sheet, cash_flow, quarterly
```

### Ratio layer (`app/integrations/screener_ratio_layer.py`)

The old parser reads `span.value` and returns null for numbers that sit in `span.number` beside a rupee sign (market cap, price, book value, dividend yield). `extract_extended_ratios()` fills **only keys that are still null**.

It also reads:

- Range tables: compounded sales growth, compounded profit growth, stock price CAGR, return on equity — keys like `sales_growth_5y`, `profit_growth_3y`, `roe_10y`, `price_cagr_1y`
- Shareholding pattern: `fii_holding`, `dii_holding`, `promoter_holding`, plus `_change` (latest minus previous quarter) and `_change_3y`

Which extended keys are **consumed** today versus **only cached**:

| Key group | Parsed by `FundamentalEngine` | Used by ranked scan | Used by institutional presets |
|-----------|-------------------------------|---------------------|-------------------------------|
| `market_cap`, `current_price`, `high_price`, `low_price`, `book_value`, `face_value` | Yes (pass-through; `pb` is derived from price / book value) | Only `pb` (via FUND_FACTORS) | `pb` ranked in GARP; `market_cap`, `current_price` reported as context |
| `sales_growth_*`, `profit_growth_*` (10y/5y/3y/ttm) | Yes | No | Gates on the 3y pair; 5y / TTM ranked |
| `price_cagr_*` | Yes | No | No (cached only) |
| `roe_*` history | Yes | No | `roe_5y` ranked in quality_accumulation |
| `fii_holding`, `dii_holding`, `*_change`, `*_change_3y` | Yes, plus derived `institutional_holding{,_change,_change_3y}` = FII + DII | No | Gates and ranking |
| `promoter_holding_change{,_3y}` | Yes | No | No (cached only) |

The ranked scan (`ScoringEngine`, `FilterEngine`) is unchanged by the layer apart from the corrected `pb`. Promoter holding used in filters still comes from `shareholding`, not from this layer.

Cache state: all **750** symbols of universes A–D have a fundamentals JSON with the extended ratios (fetched 2 October 2026). Refresh cadence that fits the data: the 15-day TTL as a baseline; weekly for about three weeks after each quarter end (mid-Jan, mid-Apr, mid-Jul, mid-Oct) while results and shareholding patterns land; prices daily through Fyers.

### Standalone result layer (`app/integrations/screener_result_layer.py`)

Some consolidated pages return P&L / balance sheet / cash flow / quarterly as labels with no `Mon YYYY` or `TTM` columns. `needs_standalone_layer()` is true only when at least one of those sections is present and **none** of them has a period column. Empty sections do not trigger a second fetch.

### PE history

`fetch_pe_history(company_id)` calls:

`https://www.screener.in/api/company/{id}/chart/?q=Price+to+Earning-Median+PE-EPS&days=1825`

`pe_series_from_chart()` keeps the dataset whose metric is `Price to Earning`. Used by the deep-value screen. Cached as dataset `pe_history` for **1 day**.

---

## 6. Engines

### TechnicalEngine

Needs a daily OHLCV frame. Produces returns, RSI, MACD, EMAs, ATR, Bollinger, ADX, Supertrend, Ichimoku, Fibonacci, VWAP, volume trend, breakout, 52w proximity, beta proxy, average daily value. Ichimoku forward rows are stripped so the last row is a real bar.

### FundamentalEngine.parse()

Turns the Screener dict into flat metrics: PE, PB, ROE, ROCE, D/E, dividend yield, PEG, EV/EBITDA, promoter holding and pledging, revenue/PAT/EBITDA CAGRs, margins, interest coverage, debt, OCF, FCF, earnings quality, negative OCF years. Missing input returns `{}`.

Rules worth knowing:

- **P/B correction (2026-10-03).** Screener's headline `book_value` is rupees per share, not a multiple. `pb` is an explicit `price_to_book` / `p/b` / `pb` key when present, else `current_price / book_value` when both are positive, else absent. Before this fix the raw book value was being ranked as P/B.
- Extended keys are passed through under the same names (`market_cap`, `current_price`, `sales_growth_3y`, `roe_5y`, `fii_holding_change_3y`, …) and `institutional_holding`, `institutional_holding_change`, `institutional_holding_change_3y` are derived as FII + DII when both sides exist.
- `shareholder_equity` = Equity Capital + Reserves from the balance sheet, and `debt_to_equity_calc` = Borrowings / that. These are additive: the legacy `net_worth` key still holds the first "Equity" row (which on Screener is paid-up capital) and `debt_to_equity` is still only filled when Screener publishes it (it normally does not, so the ranked scan's `high_debt` filter effectively sees 0).
- Substring key lookup skips history variants, so a missing headline `roe` cannot be satisfied by `roe_3y`, and a PE key is not mistaken for PEG.

### SentimentEngine

Market-level FII/DII applied to every symbol. `analyst_score` is a proxy from ROE + PAT CAGR. `insider_buying` is a proxy from volume trend + 1M return. `beta` comes from the technical engine. `oi_change` is the stock-future open-interest change when the snapshot has one; names without a future omit the key and score **50**. `news_sentiment` is still unfilled and scores 50. Higher `oi_change` scores higher (the factor is already `lower_is_better=False`). It is 10% of the sentiment pillar.

### ScoringEngine

Percentile rank inside the scanned universe, 0–100. Missing factors score **50**.

- 19 fundamental factors in `FUND_FACTORS`
- 9 technical factors in `TECH_FACTORS`
- 7 sentiment factors in `SENT_FACTORS`

RSI, ATR, and beta use strategy curves. Extended strategies alias onto a core curve via `STRATEGY_CURVE_ALIAS` (for example `multibagger` → `growth`, `intraday_momentum` → `swing`).

Composite = weighted blend of fund, tech, and sentiment pillar scores.

### FilterEngine (before scoring)

| Reason | Rule |
|--------|------|
| `regulatory_ban` | Symbol on the F&O ban list in the NSE snapshot. Empty when the snapshot is missing |
| `data_incomplete` | Missing data above `max_missing_pct` (0.20) |
| `high_pledging` | Promoter pledging > 60% |
| `high_debt` | D/E > 3, or > 8 for BFSI / NBFC |
| `negative_ocf_3y` | OCF negative in 3 of the last 3 years |
| `negative_pat` | PAT CAGR < -50%. Skipped when strategy is `contrarian` |
| `low_liquidity` | Avg daily value < ₹1 Cr (`min_daily_value_inr` = 10_000_000) |
| `insufficient_history` | Fewer bars than ~60% of 3 years of sessions |
| `circuit_hit` | Absolute quote change ≥ 19.5% |

Completeness: if Screener was skipped and there is no cache, only price fields count. If Screener ran, PE and ROE/ROCE are required as well. A symbol with a cached fundamentals file is never marked `screener_skipped`.

### OutputEngine and verdicts

Entry zone, stop, and targets are built from support/resistance and ATR. Verdict is **scan-relative** (`score_derivation.verdict`):

| Verdict | When percentile is supplied (production path) |
|---------|-----------------------------------------------|
| AVOID | Warning contains `HIGH PLEDGING` |
| SELL | Risk > 78, or percentile ≤ 25, or composite < 42 |
| BUY | Percentile ≥ 80 and risk < 62 and composite ≥ 52 |
| HOLD | Everything else |

Absolute `composite >= 75` is only the fallback when no percentile is passed. Real blended scores usually peak around 60–65, so BUY means “strong inside this scan”, not an absolute quality grade.

### SMC, setups, sector, macro

- SMC heuristics: order blocks, BOS/CHOCH, liquidity sweep → `smc_score` and signals.
- Setup labels: `breakout`, `squeeze`, `pullback`, `reversal`, `momentum_continuation`, `consolidation`, `high_volatility`.
- Sector rotation: sectors ranked by average 6M return and ROE. Strongest ×1.1, weakest ×0.9 on the composite, then re-rank.
- Macro risk-on score 0–100: `risk_on` ≥ 60, `risk_off` ≤ 40, else `neutral`.
- Market regime (`bull` / `sideways` / `bear`) uses breadth above EMA 200, average 6M return, and the macro score. `REGIME_HINTS` suggests which strategies to overweight.

---

## 7. Deep-value screen (separate from the ranked scan)

Pure rules: `app/engines/deep_value_screen.py`. I/O: `app/services/deep_value_runner.py`. CLI: `deep_value` in `app/cli/main.py`.

Five criteria. Default pass = **all 5**. `--required` lowers that (N of 5).

| Key | Pass when |
|-----|-----------|
| `corrected_from_high` | Last close is at least 30% below the high of the trailing 5-year window (`high` column) |
| `pe_attractive` | Current PE > 0 and strictly below the median of positive historical PEs |
| `quarterly_growth` | Latest quarter YoY growth is positive for **both** Sales and Net Profit |
| `institutional_rising` | Combined FII + DII holding rose in each of the last 2 quarterly steps |
| `future_scope` | `revenue_cagr_3y` ≥ 10, `pat_cagr_3y` ≥ 10, `roce` ≥ 15. Any missing field fails |

Missing price history skips the symbol. Other missing inputs fail that criterion (fail closed).

```bash
python -m app.cli.main deep-value --universes A,B --min-correction 30 --required 5
```

Typer exposes the command as `deep-value`. CSV: `outputs/deep_value_{YYYYMMDD_HHMM}.csv`. Near misses are stocks short by exactly one criterion when `--required` is 5.

Cache behavior specific to this runner:

- Price: reuse cache only if the date span is ≥ 1600 days; otherwise refetch 1825 days from Fyers.
- Fundamentals: reuse cache only if `shareholding_history` is present. Older cache files are refetched.
- PE series: dataset `pe_history`, TTL 1 day. Needs `company_id` on the fundamentals payload.

There is **no** `/v1` deep-value route and **no** UI for this screen.

---

## 7A. Institutional scanner presets (separate from both flows above)

Pure rules: `app/engines/institutional_screen.py`. I/O: `app/services/institutional_screen_runner.py`. API: `app/api/v1/institutional.py` + `app/core/models/institutional.py`. CLI: `institutional-screen`. UI: second section of `app/static/index.html`. Preset weights and the ranked-scan verdict rules are unchanged. The ranked scan does read the same NSE snapshot for the ban list, `oi_change`, and the extra columns on each row.

Design (user-selected): **hybrid** thresholds — fixed conservative safety gates, then sector-relative percentile ranking of the eligible names, with a universe fallback when a sector has too few eligible peers.

### Common gates (`GateConfig` defaults, every preset)

| Gate | Pass when | Missing field |
|------|-----------|---------------|
| `sales_growth_3y_positive` | `sales_growth_3y` > 0 | fails |
| `profit_growth_3y_positive` | `profit_growth_3y` > 0 | fails |
| `roe_min` | `roe` ≥ 15 | fails |
| `roce_min` | `roce` ≥ 15 | fails — **waived for BFSI** |
| `debt_to_equity_max` | D/E ≤ 1.5, using `debt_to_equity` if Screener has it else `debt_to_equity_calc` | fails — **waived for BFSI** |
| `pledging_max` | `promoter_pledging` ≤ 10 | **passes** (public Screener page has no pledge figure) but is listed in `missing_fields` |
| `liquidity_min` | 20-day average close × volume ≥ ₹1 Cr (`min_daily_value_inr`) | fails |
| `history_min` | price bars ≥ 453 (= 252 × 3 × 0.6, same as the ranked scan) | fails |
| `delivery_min` | latest `delivery_pct` ≥ 30 | **waived** when the snapshot is missing or the symbol is absent from the bhavcopy (`delivery_pct` listed in `missing_fields`). A present value under 30 fails |
| `bulk_block_not_net_sell` | bulk net + block net over the week ≥ 0 | no deals **passes**. A net sell fails. Snapshot missing: **waived** |
| `short_selling_light` | short quantity is 0 or absent, or at most 2% of that session's delivered quantity | above 2% fails. Snapshot missing: **waived**. Short quantity with no delivery quantity passes and lists `delivery_qty` missing |

BFSI = sector in {Financial Services, Banks, NBFC, Insurance} or the sector name contains bank / finance / financial / nbfc / insurance. Universe CSV sectors are used (e.g. "Capital Goods" is **not** BFSI). Waived gates are returned in `waived_gates`, never silently dropped.

### Presets

| Preset | Extra gates | Ranked components (weights) |
|--------|-------------|-----------------------------|
| `quality_accumulation` | `ocf_positive_3y` (`ocf_negative_years` == 0, waived for BFSI), `institutional_3y_rising` (FII+DII 3y change > 0) | quality 30% (`roe`, `roce`, `roe_5y`) · growth 25% (`sales_growth_3y`, `profit_growth_3y`, `profit_growth_5y`) · cash_conversion 15% (`earnings_quality`, `fcf_to_pat`) · leverage 10% (D/E, lower better) · accumulation 20% (FII+DII QoQ and 3y change) |
| `garp` | `valuation_available` (`pe` > 0 and `pb` > 0) | growth 35% (`sales_growth_3y`, `profit_growth_3y`, `profit_growth_ttm`) · valuation 35% (`pe`, `pb`, `peg_calc` = pe / profit_growth_3y; lower better) · quality 30% (`roe`, `roce`) |
| `institutional_accumulation` | `institutional_qoq_rising` (FII+DII QoQ > 0), `institutional_3y_rising`, `institutional_not_saturated` (FII+DII ≤ 75%) | accumulation 50% (FII+DII QoQ, FII+DII 3y, FII QoQ, DII QoQ) · quality 25% (`roe`, `roce`) · growth 25% (`profit_growth_3y`, `sales_growth_3y`) |

### Scoring

- Percentiles (`app.utils.percentile_score`) are computed **among eligible stocks only**. If the stock's sector has ≥ `min_sector_peers` (default 5) eligible names, peers = that sector and `scoring_scope = "sector"`; otherwise peers = all eligible and `scoring_scope = "universe"`.
- A missing component metric scores a neutral 50 and is appended to `missing_fields`.
- Component = mean of its metric percentiles; `score` = weighted sum (0–100); `rank` is dense, eligible only. Rejected rows have `score = rank = scoring_scope = None`.
- `raw` always reports context (`market_cap`, `current_price`, `pe`, `pb`, `roe`, `roce`, 3y growth pair, promoter holding/pledging, FII+DII level and changes, and any present NSE numbers `delivery_pct`, `oi_change_pct`, `bulk_net_shares`, `block_net_shares`, `short_sell_qty`) plus whatever the preset ranks on, `debt_to_equity_used`, and `peg_calc` when computable.
- `data_vintage` = `fundamentals=<cache fetched_at date>; price=<last bar date>; nse=<trade date, stale, or missing>` with `(stale cache; Fyers refresh failed)` appended on the price part when the price file came from an expired cache entry. The runner always loads the NSE snapshot, so `nse=` is present on screened rows. `build_stock_facts` without a snapshot omits `nse=`.

### Runner behaviour

- Universe → `UniverseLoader`. Fundamentals: fresh 15-day cache, else Screener fetch (then cached). No fundamentals → the symbol is listed in `skipped` with reason `no_fundamentals`, not screened.
- Prices: fresh 24-hour cache, else Fyers, else the **expired parquet on disk** (`CacheManager.get_stale`). A lapsed Fyers token therefore degrades the liquidity/history gates to slightly stale data instead of failing every name closed; the vintage says so.
- CSV: `outputs/institutional_{preset}_{universes}_{YYYYMMDD_HHMM}.csv`, one row per screened symbol, eligible first: base columns, `score_<component>`, `raw_<metric>`, `gate_<name>` (True/False), `failed_gates`, `waived_gates`, `missing_fields`, `data_vintage`.

```bash
python -m app.cli.main institutional-screen --preset garp --universes A,B
python -m app.cli.main institutional-screen --preset institutional_accumulation --universes A --min-sector-peers 3 --show-rejected 20 --no-csv
```

Smoke run on universe A, 3 October 2026: quality_accumulation 30 eligible / 70 rejected, garp 44 / 56, institutional_accumulation 12 / 88. Most frequent rejections: `roe_min`, `institutional_qoq_rising`, `institutional_3y_rising`, `roce_min`.

### Limitations

- Pledging cannot be gated for real: the public page does not publish it, so the gate passes and the field is flagged missing.
- Sector-relative ranking only applies where ≥ 5 eligible peers exist; on a 100-stock universe most names fall back to universe percentiles. Lower `min_sector_peers` or screen A+B+C together for more sector scopes.
- Scores are relative among survivors of the same run; they are not comparable across runs or presets, and there is no BUY/SELL label by design.
- Thresholds are fixed conservative defaults (`GateConfig`); only `min_sector_peers` is exposed through API/CLI/UI today.

---

## 8. API

Base: `http://127.0.0.1:8000` (dev server in this workspace is often `0.0.0.0:8000`).

| Method | Path | Role |
|--------|------|------|
| GET | `/` | Web UI |
| GET | `/health` | `{status, version}` |
| GET | `/docs` | Swagger |
| GET | `/v1/universes` | Categories and counts |
| GET | `/v1/strategies` | Strategies and weights |
| POST | `/v1/scan` | Sync scan, rejected above `sync_limit` |
| POST | `/v1/scan/async` | Returns `job_id` |
| GET | `/v1/scan/{scan_id}` | Stored scan |
| GET | `/v1/scan/{scan_id}/download/{csv\|pdf}` | Export file |
| GET | `/v1/jobs/{job_id}` | Async status |
| POST | `/v1/ml/portfolio/from-scan` | Weights from a stored scan |
| POST | `/v1/backtest` | Backtest request model; research path |
| POST | `/v1/watchlist` | Push symbols to a Fyers watchlist (`confirm` required) |
| POST | `/v1/alerts/evaluate` | Alert rules against a scan |
| GET | `/v1/institutional-screen/presets` | Preset catalogue: description, gates, BFSI-waived gates, components, weights, `GateConfig` defaults |
| POST | `/v1/institutional-screen` | Run one preset synchronously (`InstitutionalScreenRequest`); returns counts, `eligible`, `rejected`, `skipped`, `gate_config`, `csv_path`, disclaimer |

Institutional screen request (422 on unknown preset, unknown universe code, or empty universes):

```json
POST /v1/institutional-screen
{ "preset": "garp", "universes": ["A", "B"], "min_sector_peers": 5, "export_csv": true }
```

Example:

```json
POST /v1/scan/async
{
  "universes": ["C"],
  "strategies": ["momentum", "value"],
  "top_n": 15,
  "deep_fundamentals": true
}
```

### Web UI

`app/static/index.html`, served at `GET /`. Category checkboxes, strategy multi-select, optional blend sliders, deep-fundamentals toggle, top N, async polling, regime banner, ranked table, sector heatmap, CSV/PDF links. Calls same-origin `/v1/...`.

Below the scan grid there is a separate **Institutional scanner presets** section (own preset radio list loaded from `/v1/institutional-screen/presets`, own category checkboxes, min-peers input, "Run preset" button). It posts to `/v1/institutional-screen` synchronously and renders: counts banner, data vintage + CSV path, eligible table (rank, score with component breakdown, scope, FII+DII QoQ/3Y change, 3Y sales/profit growth, ROE, ROCE, P/E, P/B, PEG, D/E, waived gates, missing fields), a collapsible rejected table with failed gates, skipped symbols, disclaimer. It shares only the `fmt`/`selected` helpers and CSS with the scan UI.

### CLI

```bash
python -m app.cli.main universes
python -m app.cli.main scan --universes A,C --strategies momentum,value --top-n 15
python -m app.cli.main scan --json
python -m app.cli.main deep-value --universes A,B
python -m app.cli.main institutional-screen --preset garp --universes A,B
```

---

## 9. Persistence, jobs, cache

### ScanStore (fallback order)

1. In-memory dict (lost on process restart)
2. Redis, about 7 days, if `REDIS_URL` works
3. PostgreSQL via `app/db/repository.py` if the database is up

Scans still complete when Redis and Postgres are down.

### Async jobs (`app/services/scan_jobs.py`)

Celery task `app.workers.scan_tasks.run_scan_async`, else `asyncio` background task. UI polls about every 2 seconds.

### Cache (`CacheManager`)

SQLite index: `data/cache/cache_meta.db`.

| Dataset | File | Default TTL |
|---------|------|-------------|
| `price` | `data/cache/price/{SYMBOL}.parquet` | 24 hours |
| `fundamentals` | `data/cache/fundamentals/{SYMBOL}.json` | 15 days |
| `pe_history` | `data/cache/pe_history/{SYMBOL}.json` | 1 day (set by the deep-value runner) |
| `nse_snapshot` | `data/cache/nse_snapshot/MARKET.json` | 20 hours |
| Fyers token | `data/cache/fyers_token.json` | Until JWT expiry |

The normal scan **reuses any fresh fundamentals file** and does not refetch just because `shareholding_history` is missing. Only the deep-value runner does that extra check. After the ratio layer or standalone layer changes, stale fundamentals stay in cache until the 15-day TTL expires unless the cache file is deleted.

`CacheManager` also exposes `fetched_at(symbol, dataset)` (ISO timestamp from the SQLite index, used for `data_vintage`) and `get_stale(symbol, dataset)` (reads the blob regardless of TTL). Only the institutional runner uses `get_stale`, and only for prices after a Fyers refresh fails; `get()` semantics are unchanged.

---

## 10. Configuration

`app/config.py` reads `.env`. Important keys:

| Variable | Role | Default |
|----------|------|---------|
| `FYERS_APP_ID`, `FYERS_SECRET_ID`, `FYERS_REDIRECT_URI`, `FYERS_ACCESS_TOKEN` | Fyers OAuth | empty / redirect `https://127.0.0.1:5000/` |
| `SCREENER_DELAY_SECONDS` | Pause between Screener calls | 1.2 |
| `FYERS_CONCURRENCY` | Parallel history fetches | 5 |
| `PRICE_TTL_HOURS` | Price cache | 24 |
| `FUNDAMENTALS_TTL_DAYS` | Fundamentals cache | 15 |
| `MIN_DAILY_VALUE_INR` | Liquidity filter | 10000000 |
| `MIN_LISTING_YEARS` | History filter | 3 |
| `MAX_MISSING_PCT` | Completeness | 0.20 |
| `DATABASE_URL` / `DATABASE_URL_SYNC` | Postgres | `nse:nse@localhost:5432/nse_intelligence` |
| `REDIS_URL` | Redis | `redis://localhost:6379/0` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ALERTS_ON_SCAN` | Telegram after scan | alerts off |
| `SMTP_*` | Email alerts | empty |

---

## 11. Project map

```
app/
  main.py                      FastAPI app, UI at /
  config.py                    Settings
  utils.py                     logging, Fyers symbol, percentile, CAGR
  api/v1/                      scan, jobs, universe, strategies, ml, backtest, watchlist, alerts,
                               institutional (presets catalogue + run)
  cli/main.py                  scan, deep-value, institutional-screen, universes
  core/scan_orchestrator.py    ranked-scan pipeline
  core/models/scan.py          ScanRequest, RankedStock, ScanResponse
  core/models/institutional.py InstitutionalScreenRequest/Response, PresetCatalog
  engines/                     scoring, filters, technical, fundamental, sentiment,
                               output, macro, sector, smc, setup, alerts, deep_value_screen,
                               institutional_screen (GateConfig, PRESETS, run_preset)
  integrations/
    fyers_client.py
    nse_client.py
    screener_client.py         page fetch, tables, shareholding history, PE chart
    screener_ratio_layer.py    fill null top-ratios + growth ranges + holding changes
    screener_result_layer.py   standalone page when consolidated tables have no years
  services/
    data path is engines/data_fetcher.py
    deep_value_runner.py
    institutional_screen_runner.py   cache-first assembly + detailed CSV
    cache_manager.py
    scan_store.py, scan_jobs.py, redis_cache.py, notifiers.py, watchlist_pusher.py
  ml/                          heuristic scores, backtester, portfolio optimizer
  db/                          SQLAlchemy models, repository
  workers/                     Celery
  static/index.html
data/indices/                  universe CSVs
data/cache/                    parquet, JSON, cache_meta.db, fyers token
outputs/                       ranked CSV/PDF, deep_value CSV, institutional_* CSV, scan_runs.log
scripts/fyers_login.py
scripts/refresh_index_constituents.py
tests/unit/
alembic/                       001 initial, 002 scan metadata
docker-compose.yml             api, worker, postgres, redis
```

Tests worth knowing:

| File | Covers |
|------|--------|
| `test_scoring.py`, `test_strategy_weights.py` | Factors and blends |
| `test_technical.py`, `test_engines_phase2.py` | Technicals and phase-2 engines |
| `test_universe.py` | CSV load |
| `test_deep_value_screen.py`, `test_deep_value_runner.py` | Five criteria and runner assembly |
| `test_screener_history.py` | Shareholding history + PE chart parse |
| `test_screener_ratio_layer.py` | Extended ratios |
| `test_screener_result_layer.py` | Standalone fallback decision |
| `test_fundamental_engine.py` | P/B = price / book value, extended pass-through keys, FII+DII derivations, `debt_to_equity_calc`, roe-vs-roe_3y guard |
| `test_institutional_screen.py` | Every gate, BFSI waivers, missing-data behaviour, sector/universe scope, ranking, components, all three presets |
| `test_institutional_screen_runner.py` | Liquidity/history from prices, facts assembly, cache reuse vs fetch, stale-price fallback, skipped symbols, CSV columns |
| `test_institutional_api_cli.py` | `/v1/institutional-screen` + `/presets` with a fake runner, 422 validation, route mounted in `app.main`, Typer `institutional-screen` |
| `test_cache_manager.py` | `fetched_at`, `get_stale` |
| `test_ml.py` | ML helpers |

```bash
pytest tests/unit -v
```

---

## 12. How to run

```bash
cd "D:\NSE Stock Intelligence"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python scripts/fyers_login.py
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

UI: http://127.0.0.1:8000/ — docs: http://127.0.0.1:8000/docs

Optional:

```bash
docker compose up -d postgres redis
alembic upgrade head
celery -A app.workers.celery_app worker -l info
```

Full stack: `docker compose up -d` then `alembic upgrade head`.

---

## 13. RankedStock fields

`composite_score`, `fund_score`, `tech_score`, `sent_score`, `momentum_score`, `risk_score` (higher = riskier), `swing_probability`, `multibagger_probability`, `institutional_score`, `smc_score`, `verdict`, `setup_label`, `cmp`, `pe`, `roe`, `entry_zone`, `stop_loss`, `target_1`, `target_2`, `thesis`, `risks`, `catalysts`, `warnings`, `factor_breakdown`.

Scan-level: `regime`, `regime_hint`, `macro`, `sector_heatmap`, `sector_rotation`, `export_paths`, `disclaimer`.

---

## 14. Known gaps (do not “fix” these unless asked)

- Extended ratio keys are parsed by `FundamentalEngine` and used by the institutional presets (§7A), but the ranked scan's `ScoringEngine` and `FilterEngine` still ignore them apart from the corrected `pb`. `price_cagr_*` and `promoter_holding_change*` are cached only.
- The ranked scan's `high_debt` filter and `debt_to_equity` factor still read Screener's (absent) D/E, so they see 0 for almost every stock. `debt_to_equity_calc` exists but is only consumed by the institutional presets.
- `FilterEngine.NBFC_KEYWORDS` contains `"Capital"`, so "Capital Goods" gets the BFSI D/E limit (8) in the ranked scan. The institutional engine has its own BFSI test and is not affected.
- Promoter pledging is not on the public Screener page; the institutional `pledging_max` gate passes with the field flagged missing.
- `news_sentiment` stays neutral. `oi_change` is filled only for names with a stock future, and a higher change scores higher even when the build-up is short.
- FII/DII “30d” values are one NSE session shared by every symbol, not a 30-day sum. Participant-wise open interest is the same kind of market-level figure.
- The institutional delivery gate at 30% rejects liquid large caps that often deliver in the mid-20s. No bulk or block deals in the week passes `bulk_block_not_net_sell`.
- Deep-value screen is CLI-only.
- ML scores are heuristics unless a model file has been trained. There is no production training set in-repo.
- `IMPLEMENTATION_PLAN.md` is the older roadmap (phases 2–6). Much of that spine already exists. Prefer this file over the plan when they disagree.
- Screener is unofficial. 404, 429, and HTML changes drop a symbol to neutral fundamentals or a failed criterion.
- Some index symbols do not resolve on Fyers. Add slug fixes only in `SYMBOL_SLUG_MAP` or the index CSV when a real mismatch is confirmed.
- Normal scans keep serving fundamentals cache for 15 days even after the parser improves.

### Operational failures

| Symptom | Usual cause |
|---------|-------------|
| Zero ranked stocks | Expired Fyers token |
| Institutional screen: many `liquidity_min` / `history_min` failures with `avg_daily_value` missing | Expired Fyers token **and** no price parquet on disk for those symbols; run a scan or `fyers_login.py` first |
| Institutional screen vintage says `stale cache` | Fyers refresh failed; gates used the last cached price file |
| Fyers “request limit reached” | Burst of history calls; throttle is already in the client |
| Every `fund_score` is 50 | `deep_fundamentals=false` or empty Screener cache |
| Port 8000 refused or in use | Another uvicorn already bound |
| Redis/Postgres warnings | Optional services down; memory store still works |

---

## 15. Where to change things

| Task | Touch |
|------|--------|
| New strategy weights | `strategy_weights.py` or `extended_strategies.py`, plus `STRATEGY_CURVE_ALIAS` if it needs an RSI/ATR/beta curve |
| New universe | CSV in `data/indices/` and `UNIVERSES` |
| New scored factor | Produce the key in an engine, then add it to `FUND_FACTORS` / `TECH_FACTORS` / `SENT_FACTORS` |
| Filter rule | `filter_engine.py` |
| Verdict thresholds | `score_derivation.py` |
| Screener field parse | `screener_client.py`, `screener_ratio_layer.py`, or `screener_result_layer.py` — keep them separate |
| Deep-value rule | `deep_value_screen.py` (pure) and tests first; runner only if I/O changes |
| Institutional gate, threshold, or preset weight | `institutional_screen.py`: `GateConfig`, `GATE_FUNCTIONS`, `PRESETS`; tests in `test_institutional_screen.py` first. Then the §7A tables here |
| Institutional CSV / data loading | `institutional_screen_runner.py` |
| Institutional API fields | `core/models/institutional.py`, `api/v1/institutional.py`, and the UI's `instRow()` |
| UI field | `app/static/index.html` and `ScanRequest` / `RankedStock` |
| Symbol slug | `SYMBOL_SLUG_MAP` |

---

## 16. Changelog

Newest first. One line per change. Update this whenever behavior changes.

- **2026-10-03** — NSE snapshot via nselib 2.5.1: one daily market file (delivery, F&O ban, bulk/block, stock-future OI change, participant OI, short selling, India VIX, corporate actions, result filings, latest FII/DII), cached 20 hours. Ban list feeds `regulatory_ban`. `oi_change` scores when a future exists. Ranked rows show the new fields. Institutional presets gain `delivery_min` (30), `bulk_block_not_net_sell`, and `short_selling_light` (2% of delivery); all three are waived when the snapshot is missing.
- **2026-10-03** — README: documented `min_sector_peers` (gates unchanged; score/rank/scope switch between sector and universe).
- **2026-10-03** — README rewritten for the three flows: UI URLs, CLI (`scan`, `institutional-screen`, `deep-value`), API curl examples, cache TTLs, and where the preset section sits on the page.
- **2026-10-03** — Institutional scanner presets: pure engine `institutional_screen.py` (conservative gates, BFSI waivers, sector-relative ranking with universe fallback, presets `quality_accumulation` / `garp` / `institutional_accumulation`), `InstitutionalScreenRunner` (cache-first, stale-price fallback, detailed CSV), `GET /v1/institutional-screen/presets`, `POST /v1/institutional-screen`, CLI `institutional-screen`, separate UI section. `CacheManager.fetched_at` / `get_stale` added.
- **2026-10-03** — `FundamentalEngine`: P/B is now `current_price / book_value` (raw book value was being ranked as P/B); extended Screener keys passed through; `institutional_holding*` = FII + DII; `shareholder_equity` and `debt_to_equity_calc` from the balance sheet; headline-vs-history key guard.
- **2026-10-03** — `SYMBOL_SLUG_MAP` trimmed to `L&TFH → LTFH`, `HEG → HEGAM` (Screener resolves `M&M`, `M&MFIN`, `NAM-INDIA` as-is); all 750 A–D symbols refetched with extended ratios.
- **2026-10-03** — Handoff doc rewritten to match the code: deep-value CLI, Screener ratio layer, standalone result layer, PE chart cache, real cache paths.
- **2026-10** — `screener_result_layer.py`: if consolidated financial tables have no year columns, use the standalone company page when that page has years.
- **2026-10** — `screener_ratio_layer.py`: fill null top ratios (rupee `span.number`), growth/ROE range tables, and FII/DII/promoter holding changes. Merged in `ScreenerClient._merge_extended_ratios` without overwriting values the old parser already found.
- **2026-09** — Deep-value screen: five criteria, `DeepValueScreenRunner`, CLI `deep-value`, PE history via Screener chart API, shareholding history rows, 5-year price window. Fundamentals cache is refetched when `shareholding_history` is absent.
- **2026-07 and earlier** — Ranked scan pipeline, eight plus extended strategies, scan-relative verdicts, web UI, CSV/PDF, Telegram, Fyers throttle and batched quotes, Ichimoku NaN fix, `deep_fundamentals` default on. See git history for the original June fixes.

---

## 17. Paste this into a new chat

```
Project: NSE Stock Intelligence
Repo: D:\NSE Stock Intelligence
Read UNDERSTAND.md and treat it as current. After you change behavior, update UNDERSTAND.md (relevant section + Changelog + Last updated).

Three flows:
1) Ranked scan — ScanOrchestrator.run() — universes A/B/C/D, strategies, deep_fundamentals.
2) Deep-value screen — CLI only — python -m app.cli.main deep-value
3) Institutional presets — POST /v1/institutional-screen, CLI institutional-screen, UI second section — quality_accumulation / garp / institutional_accumulation (see UNDERSTAND.md §7A for gates and weights).

Screener: consolidated page, standalone fallback when tables have no years, ratio layer fills null numbers + growth ranges + FII/DII changes, PE chart for deep value. P/B is price / book value.
Daily: python scripts/fyers_login.py
Tests: pytest tests/unit -v
Signals only, not investment advice.
```
