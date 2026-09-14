"""Celery scan tasks."""

import asyncio

from app.core.models.scan import ScanRequest, ScanResponse
from app.core.scan_orchestrator import ScanOrchestrator
from app.workers.celery_app import celery_app


@celery_app.task(bind=True, name="app.workers.scan_tasks.run_scan_async")
def run_scan_async(self, request_dict: dict) -> dict:
    request = ScanRequest(**request_dict)
    orchestrator = ScanOrchestrator()
    result: ScanResponse = asyncio.run(orchestrator.run(request))
    return result.model_dump(mode="json")
