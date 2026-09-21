"""Backtest endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ml.backtester import Backtester
from app.services.scan_store import ScanStore

router = APIRouter(prefix="/backtest", tags=["backtest"])
_store = ScanStore()


class BacktestRequest(BaseModel):
    scan_id: str
    top_n: int = Field(default=10, ge=1, le=50)
    years: int = Field(default=5, ge=1, le=20)


@router.post("")
async def run_backtest(req: BacktestRequest) -> dict:
    """Run simplified backtest on scan-ranked symbols (requires price cache)."""
    from app.integrations.fyers_client import FyersClient
    from datetime import datetime
    import pandas as pd

    scan = await _store.get(req.scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    fyers = FyersClient()
    price_data: dict[str, pd.DataFrame] = {}
    for r in scan.ranked[: req.top_n]:
        df = fyers.get_history(r.symbol, days=req.years * 365)
        if not df.empty:
            price_data[r.symbol] = df

    if not price_data:
        raise HTTPException(status_code=400, detail="No price history available for ranked symbols")

    # Single rebalance point proxy: use scan date vs 1 month prior
    now = pd.Timestamp(datetime.utcnow().date())
    ranked_by_date = {now: [r.symbol for r in scan.ranked]}

    result = Backtester().run(price_data, ranked_by_date, top_n=req.top_n, years=req.years)
    return {
        "cagr_pct": result.cagr,
        "sharpe": result.sharpe,
        "win_rate_pct": result.win_rate,
        "max_drawdown_pct": result.max_drawdown,
        "volatility_pct": result.volatility,
        "alpha_pct": result.alpha,
        "beta": result.beta,
        "total_trades": result.total_trades,
        "disclaimer": "Simplified backtest for research only — not investment advice.",
    }
