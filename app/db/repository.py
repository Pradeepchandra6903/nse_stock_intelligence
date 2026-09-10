"""Persist scan results to PostgreSQL."""

import json
import math
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.scan import ScanResponse
from app.db.models import Scan, ScanResult


def _sanitize_for_json(obj: Any) -> Any:
    """Replace NaN/Inf with None so the payload is valid JSON for PostgreSQL."""
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if isinstance(obj, dict):
        return {k: _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_for_json(v) for v in obj]
    return obj


class ScanRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save_scan(self, response: ScanResponse) -> uuid.UUID:
        scan_id = uuid.UUID(response.scan_id)
        scan = Scan(
            id=scan_id,
            created_at=response.created_at,
            universes=response.universes,
            strategies=response.strategies,
            regime=response.regime,
            universe_size=response.universe_size,
            scored_count=response.scored_count,
            excluded_count=response.excluded_count,
            status="done",
            metadata_json=_sanitize_for_json(response.model_dump(mode="json")),
        )
        self.session.add(scan)
        for r in response.ranked:
            self.session.add(
                ScanResult(
                    scan_id=scan_id,
                    symbol=r.symbol,
                    rank=r.rank,
                    composite_score=r.composite_score,
                    fund_score=r.fund_score,
                    tech_score=r.tech_score,
                    sent_score=r.sent_score,
                    payload=_sanitize_for_json(r.model_dump(mode="json")),
                )
            )
        await self.session.commit()
        return scan_id

    async def get_scan(self, scan_id: uuid.UUID) -> dict[str, Any] | None:
        from sqlalchemy import select

        result = await self.session.execute(select(Scan).where(Scan.id == scan_id))
        scan = result.scalar_one_or_none()
        if not scan:
            return None
        rows = await self.session.execute(
            select(ScanResult).where(ScanResult.scan_id == scan_id).order_by(ScanResult.rank)
        )
        return {
            "scan": scan,
            "results": list(rows.scalars().all()),
        }
