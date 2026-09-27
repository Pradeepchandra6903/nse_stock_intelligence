# NSE Stock Intelligence — Implementation Plan

Roadmap to close gaps vs the institutional scanner spec and the advanced quant features list.

## Current baseline (Phase 1 complete)

- Universe A/B/C/D, 8 strategies, FYERS + Screener + NSE flows
- Rule-based multi-factor scoring, hard filters, CSV/PDF export
- Docker, FastAPI, CLI, Celery scaffold, ML/backtest/optimizer stubs

---

## Phase 2 — Product spine (Week 1)

**Goal:** Every scan is persisted, retrievable, and returns the full scorecard.

| # | Deliverable | Files |
|---|-------------|-------|
| 2.1 | Expanded `RankedStock` / `ScanResponse` fields | `app/core/models/scan.py` |
| 2.2 | Derived scores: momentum, risk, swing %, multibagger %, verdict | `app/engines/score_derivation.py` |
| 2.3 | `ScanStore`: PostgreSQL persist + Redis cache + memory fallback | `app/services/scan_store.py` |
| 2.4 | Wire orchestrator + `/v1/scan` + jobs to `ScanStore` | `scan_orchestrator.py`, `api/v1/scan.py` |
| 2.5 | Run audit log (timestamp, universe, strategy, top 5) | `outputs/scan_runs.log` + DB column |
| 2.6 | Alembic `002`: `scan_jobs`, extended JSON on scans | `alembic/versions/002_*.py` |

**Acceptance:** `POST /v1/scan` → `GET /v1/scan/{id}` works after API restart; Redis optional.

---

## Phase 3 — Technical + SMC (Week 2)

**Goal:** Rich technical factor set and setup labels on every ranked stock.

| # | Deliverable | Files |
|---|-------------|-------|
| 3.1 | ADX, Bollinger, VWAP, Supertrend, Ichimoku, Fib levels | `app/engines/technical_engine.py` |
| 3.2 | Volume profile proxy (POC / value area) | `technical_engine.py` |
| 3.3 | SMC: order blocks, BOS/CHOCH, FVG, liquidity sweep heuristics | `app/engines/smc_engine.py` |
| 3.4 | Setup labels: breakout, pullback, squeeze, reversal | `app/engines/setup_engine.py` |
| 3.5 | Feed SMC + setups into scoring & output thesis | `scan_orchestrator.py`, `output_engine.py` |

**Acceptance:** Ranked CSV includes `setup_label`, `smc_score`; technical factors B11+ in breakdown.

---

## Phase 4 — Macro + sector rotation (Week 2–3)

**Goal:** Regime-aware scans with sector leadership context.

| # | Deliverable | Files |
|---|-------------|-------|
| 4.1 | Macro fetch: USDINR, crude, India 10Y proxy, VIX proxy | `app/engines/macro_engine.py` |
| 4.2 | Risk-on / risk-off score (0–100) | `macro_engine.py` |
| 4.3 | Sector RS vs universe + momentum rank | `app/engines/sector_rotation_engine.py` |
| 4.4 | Attach `macro_regime`, `sector_leaders` to `ScanResponse` | `scan_orchestrator.py` |

**Acceptance:** Scan response includes `risk_on_score` and top 3 sectors by relative strength.

---

## Phase 5 — Alerts (Week 3)

**Goal:** Actionable notifications outside the API.

| # | Deliverable | Files |
|---|-------------|-------|
| 5.1 | Alert rules: breakout, volume spike, top rank, sector shift | `app/engines/alert_engine.py` |
| 5.2 | Telegram + SMTP email notifiers | `app/services/notifiers.py` |
| 5.3 | `POST /v1/alerts/evaluate` after scan | `app/api/v1/alerts.py` |
| 5.4 | Config: `TELEGRAM_*`, `SMTP_*` in `.env.example` | `.env.example` |

**Acceptance:** Optional Telegram message on scan complete with top 3 symbols.

---

## Phase 6 — Productize research tools (Week 4)

**Goal:** Backtest and portfolio APIs use real scan outputs.

| # | Deliverable | Files |
|---|-------------|-------|
| 6.1 | `POST /v1/backtest` with price cache + ranked history | `api/v1/backtest.py` |
| 6.2 | `POST /v1/portfolio/optimize` from `scan_id` | `api/v1/ml.py` |
| 6.3 | ML train hook (optional): label from forward returns | `ml/scoring_model.py` |
| 6.4 | Integration tests + README update | `tests/`, `README.md` |

---

## Dependency order

```mermaid
flowchart LR
  P2[Phase 2 Persist + Scores] --> P3[Phase 3 Technical SMC]
  P2 --> P4[Phase 4 Macro Sector]
  P3 --> P5[Phase 5 Alerts]
  P4 --> P5
  P2 --> P6[Phase 6 Backtest Portfolio]
```

## Environment

```bash
docker compose up -d postgres redis
alembic upgrade head
uvicorn app.main:app --reload
celery -A app.workers.celery_app worker -l info
```

## Out of scope (later)

- Streamlit/React dashboard
- FYERS WebSocket live stream
- Full NSE bhavcopy pipeline for delivery %
- Trained production ML model (needs historical label dataset)
