"""ML and portfolio API endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ml.portfolio_optimizer import PortfolioOptimizer
from app.services.scan_store import ScanStore

router = APIRouter(prefix="/ml", tags=["ml"])
_store = ScanStore()


class OptimizeFromScanRequest(BaseModel):
    scan_id: str
    method: str = Field(default="equal_weight", pattern="^(equal_weight|risk_parity|sector_balanced)$")
    top_n: int = Field(default=15, ge=1, le=50)


@router.post("/portfolio/optimize")
def optimize_portfolio(
    symbols: list[str],
    sectors: dict[str, str],
    method: str = "equal_weight",
) -> list[dict]:
    opt = PortfolioOptimizer()
    if method == "risk_parity":
        vols = {s: 0.03 for s in symbols}
        alloc = opt.risk_parity(symbols, vols, sectors)
    elif method == "sector_balanced":
        alloc = opt.sector_balanced(symbols, sectors)
    else:
        alloc = opt.equal_weight(symbols, sectors)
    return [{"symbol": a.symbol, "weight": a.weight, "sector": a.sector} for a in alloc]


@router.get("/strategies/extended")
def extended_strategies() -> dict:
    from app.engines.extended_strategies import EXTENDED_STRATEGIES

    return EXTENDED_STRATEGIES


@router.post("/portfolio/from-scan")
async def optimize_from_scan(req: OptimizeFromScanRequest) -> list[dict]:
    scan = await _store.get(req.scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    import pandas as pd

    rows = [{"symbol": r.symbol, "composite_score": r.composite_score, "atr_pct": 3} for r in scan.ranked]
    scores_df = pd.DataFrame(rows)
    sectors = {r.symbol: r.sector for r in scan.ranked}
    opt = PortfolioOptimizer()
    alloc = opt.optimize_from_scores(scores_df, sectors, method=req.method, top_n=req.top_n)
    return [{"symbol": a.symbol, "weight": a.weight, "sector": a.sector} for a in alloc]
