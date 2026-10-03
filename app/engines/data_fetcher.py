"""Orchestrate parallel data fetch for all symbols."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from app.config import settings
from app.engines.universe_loader import StockMeta
from app.integrations.fyers_client import FyersClient
from app.integrations.nse_client import NSEClient
from app.integrations.nse_snapshot import NseMarketSnapshot
from app.integrations.screener_client import ScreenerClient
from app.services.cache_manager import CacheManager

logger = logging.getLogger(__name__)

REQUIRED_PRICE_FIELDS = ["close", "volume", "high", "low"]
REQUIRED_FUND_FIELDS = ["pe", "roe", "debt_to_equity"]


@dataclass
class SymbolData:
    meta: StockMeta
    price_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    fundamentals: dict[str, Any] = field(default_factory=dict)
    quote: dict[str, Any] = field(default_factory=dict)
    delivery_pct: float | None = None
    delivery_qty: float | None = None
    oi_change_pct: float | None = None
    bulk_net_shares: float | None = None
    block_net_shares: float | None = None
    short_sell_qty: float | None = None
    recent_corporate_action: str | None = None
    recent_result: str | None = None
    missing_pct: float = 0.0
    complete: bool = True
    screener_skipped: bool = False


class DataFetcher:
    def __init__(self) -> None:
        self.fyers = FyersClient()
        self.screener = ScreenerClient()
        self.nse = NSEClient()
        self.cache = CacheManager()
        self.market_flows: dict[str, float] = {}
        self.snapshot = NseMarketSnapshot.empty()
        self.incomplete: list[str] = []
        self._quotes: dict[str, dict] = {}

    async def fetch_all(
        self,
        stocks: list[StockMeta],
        skip_screener: bool = False,
    ) -> list[SymbolData]:
        self.snapshot = await self.nse.get_market_snapshot()
        self.market_flows = {
            "fii_net_30d": self.snapshot.fii_net_30d,
            "dii_net_30d": self.snapshot.dii_net_30d,
        }

        # Quotes are fetched once in batches (up to 50 symbols/call) instead of
        # one request per symbol, drastically cutting Fyers API load.
        loop = asyncio.get_event_loop()
        all_symbols = [s.symbol for s in stocks]
        self._quotes = await loop.run_in_executor(None, self.fyers.get_quotes, all_symbols)

        sem = asyncio.Semaphore(settings.fyers_concurrency)

        async def _fetch_one(stock: StockMeta) -> SymbolData:
            async with sem:
                return await self._fetch_symbol(stock, skip_screener)

        results = await asyncio.gather(*[_fetch_one(s) for s in stocks])
        return list(results)

    async def _fetch_symbol(self, stock: StockMeta, skip_screener: bool) -> SymbolData:
        sym = stock.symbol
        sd = SymbolData(meta=stock)

        # Price
        cached = self.cache.get(sym, "price")
        if cached is not None and not cached.empty:
            sd.price_df = cached
        else:
            loop = asyncio.get_event_loop()
            df = await loop.run_in_executor(None, self.fyers.get_history, sym)
            if not df.empty:
                self.cache.put(sym, "price", df, ttl_hours=self.cache.price_ttl())
            sd.price_df = df

        # Quote (from the batched upfront fetch)
        sd.quote = self._quotes.get(sym, {})
        self._attach_nse(sd)

        # Fundamentals — always reuse cache (free); only hit the network when
        # screener is not skipped. Mark screener_skipped when we have neither.
        cached_f = self.cache.get(sym, "fundamentals")
        if cached_f:
            sd.fundamentals = cached_f
        elif not skip_screener:
            sd.fundamentals = await self.screener.fetch_fundamentals(sym)
            if sd.fundamentals:
                self.cache.put(
                    sym,
                    "fundamentals",
                    sd.fundamentals,
                    ttl_days=self.cache.fundamentals_ttl(),
                )
        else:
            sd.screener_skipped = True

        sd.missing_pct = self._calc_missing_pct(sd)
        if sd.missing_pct > settings.max_missing_pct:
            sd.complete = False
            self.incomplete.append(sym)

        return sd

    def _attach_nse(self, sd: SymbolData) -> None:
        view = self.snapshot.symbol_view(sd.meta.symbol)
        sd.delivery_pct = view["delivery_pct"]
        sd.delivery_qty = view["delivery_qty"]
        sd.oi_change_pct = view["oi_change_pct"]
        sd.bulk_net_shares = view["bulk_net_shares"]
        sd.block_net_shares = view["block_net_shares"]
        sd.short_sell_qty = view["short_sell_qty"]
        sd.recent_corporate_action = view["recent_corporate_action"]
        sd.recent_result = view["recent_result"]

    def _calc_missing_pct(self, sd: SymbolData) -> float:
        required = 0
        missing = 0

        if sd.price_df.empty:
            required += len(REQUIRED_PRICE_FIELDS)
            missing += len(REQUIRED_PRICE_FIELDS)
        else:
            for f in REQUIRED_PRICE_FIELDS:
                required += 1
                if f not in sd.price_df.columns or sd.price_df[f].isna().all():
                    missing += 1

        # Only assess fundamentals when they were actually attempted. If the
        # screener was intentionally skipped (large universe) and no cache
        # exists, completeness is judged on price data alone.
        if not sd.screener_skipped:
            ratios = sd.fundamentals.get("ratios", {})
            pe_val = ratios.get("stock_p/e") or ratios.get("stock_p.e") or ratios.get("pe") or ratios.get("p/e")
            roe_val = ratios.get("roe") or ratios.get("roce")

            required += 2
            if pe_val is None:
                missing += 1
            if roe_val is None:
                missing += 1

        return missing / required if required else 1.0
