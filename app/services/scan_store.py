"""Persist and retrieve scan results: PostgreSQL + Redis + memory fallback."""

import logging
import uuid
from typing import Any

from app.config import settings
from app.core.models.scan import ScanResponse
from app.db.repository import ScanRepository
from app.db.session import AsyncSessionLocal
from app.services.redis_cache import RedisCache

logger = logging.getLogger(__name__)

_memory: dict[str, ScanResponse] = {}


class ScanStore:
    def __init__(self) -> None:
        self.redis = RedisCache()
        self._ttl = 86400 * 7

    async def save(self, response: ScanResponse) -> None:
        _memory[response.scan_id] = response
        self.redis.set(f"scan:{response.scan_id}", response.model_dump(mode="json"), self._ttl)
        await self._save_postgres(response)

    async def get(self, scan_id: str) -> ScanResponse | None:
        if scan_id in _memory:
            return _memory[scan_id]
        cached = self.redis.get(f"scan:{scan_id}")
        if cached:
            return ScanResponse(**cached)
        return await self._load_postgres(scan_id)

    @staticmethod
    async def _save_postgres(response: ScanResponse) -> None:
        try:
            async with AsyncSessionLocal() as session:
                repo = ScanRepository(session)
                await repo.save_scan(response)
        except Exception as e:
            logger.warning("PostgreSQL save skipped: %s", e)

    @staticmethod
    async def _load_postgres(scan_id: str) -> ScanResponse | None:
        try:
            async with AsyncSessionLocal() as session:
                repo = ScanRepository(session)
                data = await repo.get_scan(uuid.UUID(scan_id))
                if not data:
                    return None
                results = data["results"]
                if not results:
                    return None
                ranked = [r.payload for r in results]
                scan = data["scan"]
                return ScanResponse(
                    scan_id=str(scan.id),
                    created_at=scan.created_at,
                    universes=list(scan.universes),
                    strategies=list(scan.strategies),
                    universe_size=scan.universe_size,
                    processed_count=scan.universe_size,
                    excluded_count=scan.excluded_count,
                    scored_count=scan.scored_count,
                    data_incomplete_count=0,
                    regime=scan.regime or "sideways",
                    regime_hint={},
                    ranked=ranked,
                    sector_heatmap=[],
                    export_paths={},
                    disclaimer="",
                    data_vintage="",
                )
        except Exception as e:
            logger.debug("PostgreSQL load skipped: %s", e)
            return None
