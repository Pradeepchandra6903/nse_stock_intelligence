"""Runner for the deep-value institutional screen (universe fetch + assembly)."""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from app.engines.deep_value_screen import (
    ScreenInput,
    ScreenResult,
    period_high_from_history,
    screen_stock,
)
from app.engines.fundamental_engine import FundamentalEngine
from app.engines.universe_loader import StockMeta, UniverseLoader
from app.integrations.fyers_client import FyersClient
from app.integrations.screener_client import ScreenerClient
from app.services.cache_manager import CacheManager

logger = logging.getLogger(__name__)

HISTORY_DAYS = 1825  # ~5 years for the correction-from-high window
_MIN_HISTORY_SPAN_DAYS = 1600  # cached price must span roughly the window, else refetch


def build_screen_input(
    symbol: str,
    price_df: pd.DataFrame,
    raw_fundamentals: dict[str, Any],
    parsed_fundamentals: dict[str, float],
    pe_history: list[float],
    high_window_years: int = 5,
) -> ScreenInput | None:
    """Assemble one stock's ScreenInput; None when price data is unusable."""
    if price_df is None or price_df.empty or "close" not in price_df.columns:
        return None
    period_high = period_high_from_history(price_df, years=high_window_years)
    if period_high is None:
        return None

    price_date = None
    period_high_date = None
    if "date" in price_df.columns:
        price_date = str(pd.Timestamp(price_df["date"].iloc[-1]).date())
        if "high" in price_df.columns:
            cutoff = price_df["date"].max() - pd.DateOffset(years=high_window_years)
            window = price_df[price_df["date"] >= cutoff]
            high_idx = window["high"].idxmax()
            period_high_date = str(pd.Timestamp(window.loc[high_idx, "date"]).date())

    current_pe = parsed_fundamentals.get("pe")
    return ScreenInput(
        symbol=symbol,
        current_price=float(price_df["close"].iloc[-1]),
        period_high=period_high,
        current_pe=current_pe if current_pe else None,
        historical_pe=pe_history,
        quarterly_rows=raw_fundamentals.get("quarterly") or [],
        shareholding_rows=raw_fundamentals.get("shareholding_history") or [],
        fundamentals=parsed_fundamentals,
        price_date=price_date,
        period_high_date=period_high_date,
    )


class DeepValueScreenRunner:
    def __init__(self) -> None:
        self.fyers = FyersClient()
        self.screener = ScreenerClient()
        self.cache = CacheManager()
        self.fundamental_engine = FundamentalEngine()

    async def run(
        self,
        universe_codes: list[str],
        min_correction_pct: float = 30.0,
        required_criteria: int = 5,
    ) -> list[ScreenResult]:
        stocks = UniverseLoader().load(universe_codes)
        logger.info("Deep-value screen: %s symbols from %s", len(stocks), universe_codes)

        results: list[ScreenResult] = []
        for i, stock in enumerate(stocks, 1):
            try:
                result = await self._screen_symbol(stock, min_correction_pct, required_criteria)
            except Exception:
                logger.exception("Deep-value screen failed for %s", stock.symbol)
                continue
            if result is not None:
                results.append(result)
            if i % 25 == 0:
                logger.info("Screened %s/%s symbols", i, len(stocks))
        return results

    async def _screen_symbol(
        self,
        stock: StockMeta,
        min_correction_pct: float = 30.0,
        required_criteria: int = 5,
    ) -> ScreenResult | None:
        sym = stock.symbol

        price_df = self._get_price_history(sym)
        raw = await self._get_fundamentals(sym)
        pe_history = await self._get_pe_history(sym, raw)
        parsed = self.fundamental_engine.parse(raw)

        data = build_screen_input(sym, price_df, raw, parsed, pe_history)
        if data is None:
            logger.warning("Skipping %s: no usable price history", sym)
            return None
        return screen_stock(
            data,
            min_correction_pct=min_correction_pct,
            required_criteria=required_criteria,
        )

    def _get_price_history(self, symbol: str) -> pd.DataFrame:
        cached = self.cache.get(symbol, "price")
        if cached is not None and not cached.empty and "date" in cached.columns:
            span = (cached["date"].max() - cached["date"].min()).days
            if span >= _MIN_HISTORY_SPAN_DAYS:
                return cached

        df = self.fyers.get_history(symbol, days=HISTORY_DAYS)
        if not df.empty:
            self.cache.put(symbol, "price", df, ttl_hours=self.cache.price_ttl())
        return df

    async def _get_fundamentals(self, symbol: str) -> dict[str, Any]:
        cached = self.cache.get(symbol, "fundamentals")
        # Old cache entries predate the shareholding_history/company_id fields.
        if cached and cached.get("shareholding_history"):
            return cached

        fresh = await self.screener.fetch_fundamentals(symbol)
        if fresh:
            self.cache.put(symbol, "fundamentals", fresh, ttl_days=self.cache.fundamentals_ttl())
            return fresh
        return cached or {}

    async def _get_pe_history(self, symbol: str, raw_fundamentals: dict[str, Any]) -> list[float]:
        cached = self.cache.get(symbol, "pe_history")
        if cached:
            return cached

        company_id = raw_fundamentals.get("company_id")
        if not company_id:
            return []
        series = await self.screener.fetch_pe_history(int(company_id))
        if series:
            self.cache.put(symbol, "pe_history", series, ttl_days=1)
        return series


async def run_deep_value_screen(
    universe_codes: list[str],
    min_correction_pct: float = 30.0,
    required_criteria: int = 5,
) -> list[ScreenResult]:
    return await DeepValueScreenRunner().run(universe_codes, min_correction_pct, required_criteria)
