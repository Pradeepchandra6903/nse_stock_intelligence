# NSE Stock Intelligence

Institutional-style NSE scanner. Three separate flows: a ranked multi-factor scan, a CLI-only deep-value screen, and three institutional presets. Outputs are screening signals, not investment advice.

Handoff for new chats: [`UNDERSTAND.md`](UNDERSTAND.md).

## Features

- **Universes**: Nifty 100 (A), Midcap 150 (B), Smallcap 250 (C), Micro cap (D)
- **Ranked scan**: 8 core + extended strategies, fund / tech / sentiment scores, scan-relative verdicts, CSV + PDF
- **Institutional presets**: `quality_accumulation`, `garp`, `institutional_accumulation` — conservative gates, then sector-relative ranking. Every row shows raw values, failed gates, missing fields, and data vintage
- **Deep-value screen**: CLI only — 5-year correction, PE vs history, quarterly YoY, rising FII+DII, growth + ROCE
- **Data**: Fyers (OHLCV, quotes), Screener.in (fundamentals + PE chart), NSE (FII/DII snapshot)
- **Web UI** at `/`, FastAPI at `/v1`, Typer CLI
- **Optional**: PostgreSQL / Redis / Celery, Telegram + SMTP alerts

## Quick start

```bash
cd "D:\NSE Stock Intelligence"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Put `FYERS_APP_ID`, `FYERS_SECRET_ID`, and `FYERS_REDIRECT_URI` in `.env`, then refresh the token (do this daily):

```bash
python scripts/fyers_login.py
```

Start the server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- UI: http://127.0.0.1:8000/
- Docs: http://127.0.0.1:8000/docs

The top of the UI is the ranked scan. Scroll past **Scan** to **Institutional scanner presets** (`quality_accumulation` / `garp` / `institutional_accumulation` + **Run preset**). **Min peers for sector ranking** only changes how survivors are scored (see below). It does not change who passes the gates.

## CLI

```bash
python -m app.cli.main universes

# Ranked scan (large universes are slower; first Screener pull is cached 15 days)
python -m app.cli.main scan --universes A --strategies momentum --top-n 15
python -m app.cli.main scan --universes A,C --strategies momentum,value --top-n 15 --json

# Institutional presets (uses 15-day Screener cache + 24-hour Fyers cache)
python -m app.cli.main institutional-screen --preset quality_accumulation --universes A
python -m app.cli.main institutional-screen --preset garp --universes A,B
python -m app.cli.main institutional-screen --preset institutional_accumulation --universes A --min-sector-peers 3 --show-rejected 20 --no-csv

# Deep-value screen (CLI only)
python -m app.cli.main deep-value --universes A,B --min-correction 30 --required 5
```

CSV files land in `outputs/`:

- ranked scan: `ranked_stocks_*.csv`
- presets: `institutional_{preset}_{universes}_{YYYYMMDD_HHMM}.csv`
- deep value: `deep_value_{YYYYMMDD_HHMM}.csv`

## Min peers for sector ranking

Used only by the institutional presets (UI box, `--min-sector-peers`, API `min_sector_peers`). Default is **5**.

After the gates, each eligible stock gets percentile scores (ROE, growth, P/E, FII+DII change, …) against a peer set:

- If that stock’s **sector has at least N eligible names**, peers = that sector. The row shows `Scope: sector`.
- If the sector has **fewer than N** eligible names, peers = all eligible names. The row shows `Scope: universe`.

N is the number you set. Raw values, failed gates, and the eligible list do **not** change. Only the 0–100 score, component scores, rank, and `Scope` change.

| Setting | What you get |
|---------|----------------|
| **1–3** | More rows use sector. A cheap bank is cheap vs other banks, not vs a paint company. Thin sectors (2–3 names) make percentiles jumpy. |
| **5 (default)** | Sector ranking only where there is a real peer group. Lone names fall back to the whole shortlist. |
| **10** | On Nifty 100 alone, almost everything falls back to universe. Only a sector that produced 10+ survivors (often Financial Services) stays sector-relative. |
| **50** | Effectively always universe. Every survivor is ranked on the same list. |

Example: 8 IT, 12 banks, 3 paints, 2 telecom pass the gates.

- Min peers **5**: IT and banks scored vs their own sector; paints and telecom vs all 25.
- Min peers **10**: only banks stay sector. Infosys is compared with banks and paints too, so its rank can jump.

Use **5** on Nifty 100. Use **10** when you screen A+B or A+B+C so sectors are large enough. Use **3** if you want more sector-vs-sector ranking on a small universe and can live with noisier scores.

## API

Ranked scan — small universes can use sync; the UI uses async and polls `/v1/jobs/{job_id}`:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/scan/async ^
  -H "Content-Type: application/json" ^
  -d "{\"universes\":[\"A\"],\"strategies\":[\"momentum\"],\"top_n\":15,\"deep_fundamentals\":true}"
```

Institutional presets:

```bash
curl -s http://127.0.0.1:8000/v1/institutional-screen/presets

curl -s -X POST http://127.0.0.1:8000/v1/institutional-screen ^
  -H "Content-Type: application/json" ^
  -d "{\"preset\":\"garp\",\"universes\":[\"A\"],\"min_sector_peers\":5,\"export_csv\":true}"
```

Other useful routes: `GET /health`, `GET /v1/universes`, `GET /v1/strategies`, `GET /v1/scan/{scan_id}`, `GET /v1/scan/{scan_id}/download/csv`.

## Tests

```bash
pytest tests/unit -v
```

## Cache and refresh

| Dataset | Path | TTL |
|---------|------|-----|
| Price | `data/cache/price/{SYMBOL}.parquet` | 24 hours |
| Fundamentals | `data/cache/fundamentals/{SYMBOL}.json` | 15 days |
| PE history | `data/cache/pe_history/{SYMBOL}.json` | 1 day (deep-value) |
| Fyers token | `data/cache/fyers_token.json` | until JWT expiry |

Screener delay is 1.2s per symbol (`SCREENER_DELAY_SECONDS`). After a quarter, refetch fundamentals weekly for about three weeks. An expired Fyers token empties ranked-scan prices; the institutional runner will reuse a stale price file if one exists and mark the vintage.

## Docker (optional)

```bash
docker compose up -d postgres redis
alembic upgrade head
```

Full stack: `docker compose up -d` then `alembic upgrade head`.

## Project structure

```
app/
  api/v1/          # scan, jobs, institutional-screen, universes, strategies, ...
  cli/main.py      # scan, institutional-screen, deep-value, universes
  core/            # ScanOrchestrator + request models
  engines/         # scoring, filters, institutional_screen, deep_value_screen, ...
  integrations/    # Fyers, Screener, NSE
  services/        # cache, institutional_screen_runner, deep_value_runner
  static/          # UI (ranked scan + institutional presets)
data/indices/      # universe CSVs
data/cache/        # parquet / JSON (gitignored)
outputs/           # CSV / PDF exports
```

## Disclaimer

Signals for further due diligence only — not investment advice. Screener.in scraping is unofficial. Verify numbers independently before trading.
