"""Async job endpoints (Celery)."""

from fastapi import APIRouter, HTTPException

from app.core.models.scan import JobStatus, ScanRequest

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/scan/async")
async def enqueue_scan(request: ScanRequest) -> dict:
    from app.services.scan_jobs import enqueue_scan as _enqueue

    job_id, backend = _enqueue(request.model_dump())
    return {"job_id": job_id, "status": "pending", "backend": backend}


@router.get("/{job_id}", response_model=JobStatus)
def get_job_status(job_id: str) -> JobStatus:
    from app.services.scan_jobs import get_local_job

    local = get_local_job(job_id)
    if local:
        if local["status"] == "failed":
            return JobStatus(job_id=job_id, status="failed", error=local.get("error"))
        if local["status"] == "done":
            return JobStatus(job_id=job_id, status="done", result=local.get("result"))
        return JobStatus(job_id=job_id, status=local["status"])

    try:
        from celery.result import AsyncResult
        from app.workers.celery_app import celery_app

        task = AsyncResult(job_id, app=celery_app)
        if task.state == "PENDING":
            return JobStatus(job_id=job_id, status="pending")
        if task.state == "FAILURE":
            return JobStatus(job_id=job_id, status="failed", error=str(task.result))
        if task.state == "SUCCESS":
            return JobStatus(job_id=job_id, status="done", result=task.result)
        return JobStatus(job_id=job_id, status=task.state.lower(), progress=None)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Job not found: {e}") from e
