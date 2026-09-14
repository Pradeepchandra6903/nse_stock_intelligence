"""In-process async scan jobs when Celery is unavailable."""

import asyncio
import logging
import uuid
from typing import Any

logger = logging.getLogger(__name__)

_jobs: dict[str, dict[str, Any]] = {}
_tasks: set[asyncio.Task] = set()


async def _run_scan(job_id: str, request_dict: dict) -> None:
    from app.core.models.scan import ScanRequest
    from app.core.scan_orchestrator import ScanOrchestrator

    _jobs[job_id]["status"] = "running"
    try:
        req = ScanRequest(**request_dict)
        result = await ScanOrchestrator().run(req)
        _jobs[job_id]["status"] = "done"
        _jobs[job_id]["result"] = result.model_dump(mode="json")
    except Exception as e:
        logger.exception("Background scan %s failed", job_id)
        _jobs[job_id]["status"] = "failed"
        _jobs[job_id]["error"] = str(e)


def enqueue_local(request_dict: dict) -> str:
    """Schedule scan in the current API process (no Celery worker required)."""
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "pending", "result": None, "error": None}
    # Retain a strong reference so the background task is not garbage-collected
    # mid-run (asyncio only keeps weak references to tasks).
    task = asyncio.create_task(_run_scan(job_id, request_dict))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return job_id


def get_local_job(job_id: str) -> dict[str, Any] | None:
    return _jobs.get(job_id)


def enqueue_celery(request_dict: dict) -> str:
    from app.workers.celery_app import celery_app
    from app.workers.scan_tasks import run_scan_async

    with celery_app.connection_or_acquire() as conn:
        conn.ensure_connection(max_retries=1)
    task = run_scan_async.delay(request_dict)
    return task.id


def enqueue_scan(request_dict: dict) -> tuple[str, str]:
    """Return (job_id, backend) where backend is 'celery' or 'local'."""
    try:
        return enqueue_celery(request_dict), "celery"
    except Exception as e:
        logger.info("Celery unavailable (%s); using in-process background scan", e)
        return enqueue_local(request_dict), "local"
