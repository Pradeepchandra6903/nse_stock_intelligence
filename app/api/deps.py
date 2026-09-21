"""FastAPI dependencies."""

from app.core.scan_orchestrator import ScanOrchestrator

_orchestrator: ScanOrchestrator | None = None


def get_orchestrator() -> ScanOrchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = ScanOrchestrator()
    return _orchestrator
