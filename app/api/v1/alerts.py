"""Alert evaluation and notification endpoints."""

from fastapi import APIRouter, HTTPException

from app.config import settings
from app.core.models.scan import ScanResponse
from app.engines.alert_engine import AlertEngine
from app.services.scan_store import ScanStore

router = APIRouter(prefix="/alerts", tags=["alerts"])
_store = ScanStore()
_engine = AlertEngine()


@router.post("/evaluate/{scan_id}")
async def evaluate_alerts(scan_id: str, send_email: bool = False) -> dict:
    scan = await _store.get(scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    result = await _engine.notify(scan, email=send_email)
    return {"triggered": result.triggered, "message": result.message}


@router.post("/test")
async def test_notification() -> dict:
    from app.services.notifiers import send_email, send_telegram

    msg = "NSE Stock Intelligence — test alert"
    tg = await send_telegram(msg)
    em = send_email("NSE Intelligence Test", msg) if settings.smtp_host else False
    return {"telegram": tg, "email": em}
