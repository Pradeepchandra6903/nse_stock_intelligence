"""NSE snapshot client: cache hit, stale fallback, empty ban when nothing is cached."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import settings
from app.integrations.nse_client import DATASET, MARKET_KEY, NSEClient
from app.integrations.nse_snapshot import NseMarketSnapshot
from app.services.cache_manager import CacheManager


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CacheManager:
    monkeypatch.setattr(settings, "project_root", tmp_path)
    return CacheManager()


def _boom() -> NseMarketSnapshot:
    raise RuntimeError("nse down")


@pytest.mark.asyncio
async def test_fresh_cache_skips_the_download(cache: CacheManager):
    stored = NseMarketSnapshot(trade_date="03-10-2026", ban_symbols=["IDEA"], delivery_pct={"SBIN": 40.0})
    cache.put(MARKET_KEY, DATASET, stored.to_dict(), ttl_hours=20)
    client = NSEClient(cache=cache, download=_boom)
    loaded = await client.get_market_snapshot()
    assert loaded.fresh is True
    assert loaded.ban_symbols == ["IDEA"]
    assert await client.get_delivery_pct("SBIN") == 40.0


@pytest.mark.asyncio
async def test_failed_download_returns_stale_snapshot_without_overwriting(cache: CacheManager, monkeypatch):
    stored = NseMarketSnapshot(trade_date="03-10-2026", ban_symbols=["IDEA"])
    cache.put(MARKET_KEY, DATASET, stored.to_dict(), ttl_hours=20)
    monkeypatch.setattr(cache, "is_fresh", lambda symbol, dataset: False)
    client = NSEClient(cache=cache, download=_boom)
    loaded = await client.get_market_snapshot()
    assert loaded.fresh is False
    assert loaded.ban_symbols == ["IDEA"]
    assert await client.get_ban_list() == {"IDEA"}


@pytest.mark.asyncio
async def test_failed_download_with_no_cache_yields_an_empty_ban_list(cache: CacheManager):
    client = NSEClient(cache=cache, download=_boom)
    assert await client.get_ban_list() == set()
    assert cache.get_stale(MARKET_KEY, DATASET) is None
