"""Watchlist push endpoint."""

from fastapi import APIRouter, HTTPException

from app.core.models.scan import WatchlistPushRequest
from app.services.watchlist_pusher import WatchlistPusher

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.post("/push")
async def push_watchlist(req: WatchlistPushRequest, scan_id: str | None = None) -> dict:
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Set confirm=true to push to Fyers watchlist")

    from app.services.scan_store import ScanStore

    sid = scan_id or req.scan_id
    store = ScanStore()
    scan = await store.get(sid)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found; run a scan first")

    ranked = scan.ranked
    symbols = [r.symbol for r in ranked]
    pusher = WatchlistPusher()
    ok = pusher.push(symbols, req.watchlist_id or "0", req.top_n)
    return {"success": ok, "symbols": symbols[: req.top_n]}
