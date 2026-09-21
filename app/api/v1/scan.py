"""Scan endpoints."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.api.deps import get_orchestrator
from app.core.models.scan import ScanRequest, ScanResponse
from app.core.scan_orchestrator import ScanOrchestrator
from app.services.scan_store import ScanStore

router = APIRouter(prefix="/scan", tags=["scan"])
_scan_store = ScanStore()

_EXPORT_MEDIA = {"csv": "text/csv", "pdf": "application/pdf"}


@router.post("", response_model=ScanResponse)
async def run_scan(
    request: ScanRequest,
    orchestrator: ScanOrchestrator = Depends(get_orchestrator),
) -> ScanResponse:
    stocks_count = sum(
        1 for _ in orchestrator.universe_loader.load(request.universes)
    )
    if stocks_count > request.sync_limit:
        raise HTTPException(
            status_code=400,
            detail=f"Universe has {stocks_count} symbols; use POST /v1/scan/async for large scans",
        )
    return await orchestrator.run(request)


@router.post("/async")
async def run_scan_async_endpoint(
    request: ScanRequest,
) -> dict:
    """Enqueue large universe scan (Celery if available, else in-process background task)."""
    from app.services.scan_jobs import enqueue_scan

    job_id, backend = enqueue_scan(request.model_dump())
    return {
        "job_id": job_id,
        "status": "pending",
        "backend": backend,
        "poll_url": f"/v1/jobs/{job_id}",
    }


@router.get("/{scan_id}", response_model=ScanResponse)
async def get_scan(scan_id: str) -> ScanResponse:
    result = await _scan_store.get(scan_id)
    if not result:
        raise HTTPException(status_code=404, detail="Scan not found")
    return result


@router.get("/{scan_id}/download/{kind}")
async def download_export(scan_id: str, kind: str) -> FileResponse:
    """Download the CSV or PDF export generated for a stored scan."""
    if kind not in _EXPORT_MEDIA:
        raise HTTPException(status_code=400, detail="kind must be 'csv' or 'pdf'")
    result = await _scan_store.get(scan_id)
    if not result:
        raise HTTPException(status_code=404, detail="Scan not found")
    path_str = result.export_paths.get(kind)
    if not path_str or not Path(path_str).exists():
        raise HTTPException(status_code=404, detail=f"No {kind} export for this scan")
    path = Path(path_str)
    return FileResponse(path, media_type=_EXPORT_MEDIA[kind], filename=path.name)
