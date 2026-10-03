"""NSE market snapshot: one daily download, cached for later scans."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import date
from typing import Any

import pandas as pd

from app.integrations.nse_snapshot import NseMarketSnapshot, build_snapshot, session_candidates

logger = logging.getLogger(__name__)

MARKET_KEY = "MARKET"
DATASET = "nse_snapshot"
TTL_HOURS = 20
_PAUSE_SECONDS = 0.4


def _try_fetch(fn: Callable[[], Any]) -> Any | None:
    try:
        value = fn()
    except Exception as exc:
        logger.warning("NSE file skipped: %s", exc)
        value = None
    if isinstance(value, pd.DataFrame) and value.empty:
        value = None
    time.sleep(_PAUSE_SECONDS)
    return value


def _first_dated(dates: list[str], fetch: Callable[[str], Any]) -> tuple[str | None, Any | None]:
    for trade_date in dates:
        value = _try_fetch(lambda trade_date=trade_date: fetch(trade_date))
        if value is not None:
            return trade_date, value
    return None, None


def _optional_frames(trade_date: str) -> dict[str, Any]:
    from nselib import capital_market, derivatives

    return {
        "ban": _try_fetch(lambda: derivatives.fno_security_in_ban_period(trade_date)),
        "fo_today": _try_fetch(lambda: derivatives.fno_bhav_copy(trade_date)),
        "bulk": _try_fetch(lambda: capital_market.bulk_deal_data(period="1W")),
        "block": _try_fetch(lambda: capital_market.block_deals_data(period="1W")),
        "short": _try_fetch(lambda: capital_market.short_selling_data(period="1D")),
        "participant": _try_fetch(lambda: derivatives.participant_wise_open_interest(trade_date)),
        "vix": _try_fetch(lambda: capital_market.india_vix_data(period="1M")),
        "actions": _try_fetch(lambda: capital_market.corporate_actions_for_equity(period="1M")),
        "filings": _try_fetch(
            lambda: capital_market.financial_results_for_equity(period="1M", fin_period="Quarterly")
        ),
        "flows": _try_fetch(capital_market.fii_dii_trading_activity),
    }


def download_live_snapshot() -> NseMarketSnapshot:
    """Download one session of market-wide NSE files. Raises if the cash bhavcopy is missing."""
    from nselib import capital_market, derivatives

    dates = session_candidates(date.today(), 5)
    trade_date, cash = _first_dated(dates, capital_market.bhav_copy_with_delivery)
    if trade_date is None:
        raise RuntimeError("NSE cash bhavcopy unavailable")
    prior_dates = dates[dates.index(trade_date) + 1 :]
    _, fo_prior = _first_dated(prior_dates, derivatives.fno_bhav_copy)
    frames = _optional_frames(trade_date)
    return build_snapshot(trade_date=trade_date, cash=cash, fo_prior=fo_prior, fresh=True, **frames)


class NSEClient:
    def __init__(
        self,
        cache: Any | None = None,
        download: Callable[[], NseMarketSnapshot] | None = None,
    ) -> None:
        self._cache = cache
        self._download = download or download_live_snapshot

    def _cache_manager(self) -> Any:
        if self._cache is None:
            from app.services.cache_manager import CacheManager

            self._cache = CacheManager()
        return self._cache

    async def get_market_snapshot(self) -> NseMarketSnapshot:
        cache = self._cache_manager()
        cached = cache.get(MARKET_KEY, DATASET)
        if isinstance(cached, dict):
            snap = NseMarketSnapshot.from_dict(cached)
            snap.fresh = True
            return snap
        return await self._refresh(cache)

    async def _refresh(self, cache: Any) -> NseMarketSnapshot:
        loop = asyncio.get_event_loop()
        try:
            snap = await loop.run_in_executor(None, self._download)
        except Exception as exc:
            logger.warning("NSE snapshot download failed: %s", exc)
            return self._stale_or_empty(cache)
        cache.put(MARKET_KEY, DATASET, snap.to_dict(), ttl_hours=TTL_HOURS)
        snap.fresh = True
        return snap

    def _stale_or_empty(self, cache: Any) -> NseMarketSnapshot:
        stale = cache.get_stale(MARKET_KEY, DATASET)
        if isinstance(stale, dict):
            snap = NseMarketSnapshot.from_dict(stale)
            snap.fresh = False
            return snap
        return NseMarketSnapshot.empty()

    async def get_fii_dii_flow(self) -> dict[str, float]:
        snap = await self.get_market_snapshot()
        return {"fii_net_30d": snap.fii_net_30d, "dii_net_30d": snap.dii_net_30d}

    async def get_ban_list(self) -> set[str]:
        snap = await self.get_market_snapshot()
        if not snap.available():
            return set()
        return set(snap.ban_symbols)

    async def get_delivery_pct(self, symbol: str) -> float | None:
        snap = await self.get_market_snapshot()
        return snap.delivery_pct.get(symbol)
