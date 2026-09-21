"""Universe endpoints."""

from fastapi import APIRouter

from app.core.models.scan import UniverseInfo
from app.engines.universe_loader import UniverseLoader

router = APIRouter(prefix="/universes", tags=["universes"])


@router.get("", response_model=list[UniverseInfo])
def list_universes() -> list[UniverseInfo]:
    loader = UniverseLoader()
    return [UniverseInfo(**u) for u in loader.universe_info()]
