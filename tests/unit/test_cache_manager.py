"""CacheManager: fetched_at lookup used for data-vintage reporting."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import settings
from app.services.cache_manager import CacheManager


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CacheManager:
    monkeypatch.setattr(settings, "project_root", tmp_path)
    return CacheManager()


def test_fetched_at_is_none_for_unknown_symbol(cache: CacheManager):
    assert cache.fetched_at("NOPE", "fundamentals") is None


def test_get_stale_returns_expired_entries_that_get_hides(cache: CacheManager, monkeypatch: pytest.MonkeyPatch):
    import pandas as pd

    df = pd.DataFrame({"date": pd.date_range("2026-09-01", periods=3), "close": [1.0, 2.0, 3.0]})
    cache.put("ABC", "price", df, ttl_hours=1)
    monkeypatch.setattr(cache, "is_fresh", lambda symbol, dataset: False)
    assert cache.get("ABC", "price") is None
    stale = cache.get_stale("ABC", "price")
    assert stale is not None and len(stale) == 3
    assert cache.get_stale("NOPE", "price") is None


def test_fetched_at_returns_iso_timestamp_after_put(cache: CacheManager):
    cache.put("ABC", "fundamentals", {"ratios": {}}, ttl_days=15)
    stamp = cache.fetched_at("ABC", "fundamentals")
    assert stamp is not None
    assert stamp[:4].isdigit() and "T" in stamp
