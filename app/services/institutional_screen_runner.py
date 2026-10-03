"""Runner for the institutional scanner presets: cache-first data assembly + CSV export.

All market/fundamental I/O lives here; `app.engines.institutional_screen` stays pure.
Price data comes from the 24-hour Fyers cache and fundamentals from the 15-day
Screener cache; a network fetch happens only when a cache entry is missing or stale.
"""

from __future__ import annotations

import asyncio
import csv
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import settings
from app.engines.fundamental_engine import FundamentalEngine
from app.engines.institutional_screen import GateConfig, ScreenOutcome, StockFacts, run_preset
from app.engines.universe_loader import StockMeta, UniverseLoader
from app.integrations.nse_snapshot import NseMarketSnapshot

logger = logging.getLogger(__name__)

_LIQUIDITY_WINDOW = 20  # trading days, same as TechnicalEngine.avg_daily_value

CSV_BASE_COLUMNS = (
    "symbol", "sector", "preset", "eligible", "rank", "score", "scoring_scope",
    "failed_gates", "waived_gates", "missing_fields", "data_vintage",
)


@dataclass
class ScreenRun:
    preset: str
    universes: list[str]
    run_at: str
    results: list[ScreenOutcome]
    skipped: list[dict[str, str]] = field(default_factory=list)
    csv_path: Path | None = None

    @property
    def eligible(self) -> list[ScreenOutcome]:
        return [r for r in self.results if r.eligible]

    @property
    def rejected(self) -> list[ScreenOutcome]:
        return [r for r in self.results if not r.eligible]


# ---------------------------------------------------------------------------
# Pure assembly helpers (unit-tested without I/O)
# ---------------------------------------------------------------------------


def liquidity_from_prices(
    price_df: pd.DataFrame | None,
) -> tuple[float | None, int | None, str | None]:
    """(20-day avg traded value, bar count, last bar date) from an OHLCV frame."""
    if price_df is None or price_df.empty or "close" not in price_df.columns:
        return None, None, None
    avg_value = None
    if "volume" in price_df.columns:
        traded = price_df["close"] * price_df["volume"]
        avg_value = float(traded.tail(_LIQUIDITY_WINDOW).mean())
    price_date = None
    if "date" in price_df.columns:
        price_date = str(pd.Timestamp(price_df["date"].iloc[-1]).date())
    return avg_value, int(len(price_df)), price_date


def _vintage(
    fundamentals_vintage: str | None,
    price_date: str | None,
    price_stale: bool,
    nse_label: str | None = None,
) -> str:
    fund = (fundamentals_vintage or "unknown")[:10]
    price = price_date or "unknown"
    if price_stale and price_date:
        price += " (stale cache; Fyers refresh failed)"
    text = f"fundamentals={fund}; price={price}"
    if nse_label is not None:
        text += f"; nse={nse_label}"
    return text


def _nse_label(snapshot: NseMarketSnapshot | None) -> str:
    if snapshot is None or not snapshot.available():
        return "missing"
    label = snapshot.trade_date or "undated"
    if not snapshot.fresh:
        label += " (stale)"
    return label


def build_stock_facts(
    meta: StockMeta,
    price_df: pd.DataFrame | None,
    raw_fundamentals: dict[str, Any],
    fundamentals_vintage: str | None,
    engine: FundamentalEngine | None = None,
    price_stale: bool = False,
    snapshot: NseMarketSnapshot | None = None,
) -> StockFacts:
    parsed = (engine or FundamentalEngine()).parse(raw_fundamentals)
    avg_value, history_days, price_date = liquidity_from_prices(price_df)
    sector = meta.sector or str(raw_fundamentals.get("sector") or "Unknown")
    view = snapshot.symbol_view(meta.symbol) if snapshot is not None and snapshot.available() else {}
    return StockFacts(
        symbol=meta.symbol,
        sector=sector,
        fundamentals=parsed,
        avg_daily_value=avg_value,
        history_days=history_days,
        data_vintage=_vintage(
            fundamentals_vintage,
            price_date,
            price_stale,
            _nse_label(snapshot) if snapshot is not None else None,
        ),
        nse_available=snapshot.available() if snapshot is not None else True,
        delivery_pct=view.get("delivery_pct"),
        delivery_qty=view.get("delivery_qty"),
        oi_change_pct=view.get("oi_change_pct"),
        bulk_net_shares=view.get("bulk_net_shares"),
        block_net_shares=view.get("block_net_shares"),
        short_sell_qty=view.get("short_sell_qty"),
    )


def _csv_columns(results: list[ScreenOutcome]) -> list[str]:
    components = sorted({name for r in results for name in r.components})
    raws = sorted({name for r in results for name in r.raw})
    gates = sorted({name for r in results for name in r.gates})
    return [
        *CSV_BASE_COLUMNS,
        *(f"score_{c}" for c in components),
        *(f"raw_{r}" for r in raws),
        *(f"gate_{g}" for g in gates),
    ]


def _csv_row(outcome: ScreenOutcome) -> dict[str, Any]:
    row: dict[str, Any] = {
        "symbol": outcome.symbol,
        "sector": outcome.sector,
        "preset": outcome.preset,
        "eligible": outcome.eligible,
        "rank": outcome.rank if outcome.rank is not None else "",
        "score": outcome.score if outcome.score is not None else "",
        "scoring_scope": outcome.scoring_scope or "",
        "failed_gates": ";".join(outcome.failed_gates),
        "waived_gates": ";".join(outcome.waived_gates),
        "missing_fields": ";".join(outcome.missing_fields),
        "data_vintage": outcome.data_vintage or "",
    }
    row.update({f"score_{k}": v for k, v in outcome.components.items()})
    row.update({f"raw_{k}": v for k, v in outcome.raw.items()})
    row.update({f"gate_{k}": v for k, v in outcome.gates.items()})
    return row


def write_results_csv(results: list[ScreenOutcome], path: Path) -> Path:
    """One row per screened symbol; eligible first (already ordered by the engine)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = _csv_columns(results)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, restval="")
        writer.writeheader()
        for outcome in results:
            writer.writerow(_csv_row(outcome))
    return path


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


class InstitutionalScreenRunner:
    def __init__(
        self,
        cache: Any | None = None,
        fyers: Any | None = None,
        screener: Any | None = None,
        universe_loader: Any | None = None,
        nse: Any | None = None,
    ) -> None:
        # Lazy imports keep unit tests free of Fyers/Screener client construction.
        if cache is None:
            from app.services.cache_manager import CacheManager

            cache = CacheManager()
        if fyers is None:
            from app.integrations.fyers_client import FyersClient

            fyers = FyersClient()
        if screener is None:
            from app.integrations.screener_client import ScreenerClient

            screener = ScreenerClient()
        self.cache = cache
        self.fyers = fyers
        self.screener = screener
        self.universe_loader = universe_loader or UniverseLoader()
        self.nse = nse
        self.fundamental_engine = FundamentalEngine()

    async def run(
        self,
        preset: str,
        universe_codes: list[str],
        config: GateConfig | None = None,
        output_dir: Path | None = None,
        export_csv: bool = True,
    ) -> ScreenRun:
        stocks = self.universe_loader.load(universe_codes)
        logger.info("Institutional screen '%s': %s symbols from %s", preset, len(stocks), universe_codes)
        snapshot = await self._load_snapshot()
        facts, skipped = await self._collect_facts(stocks, snapshot)
        results = run_preset(preset, facts, config)
        run = ScreenRun(
            preset=preset,
            universes=list(universe_codes),
            run_at=datetime.now().isoformat(timespec="seconds"),
            results=results,
            skipped=skipped,
        )
        if export_csv:
            run.csv_path = self._export(run, output_dir)
        return run

    async def _load_snapshot(self) -> NseMarketSnapshot:
        if self.nse is None:
            from app.integrations.nse_client import NSEClient

            self.nse = NSEClient()
        try:
            return await self.nse.get_market_snapshot()
        except Exception:
            logger.exception("NSE snapshot failed; institutional NSE gates will be waived")
            return NseMarketSnapshot.empty()

    async def _collect_facts(
        self, stocks: list[StockMeta], snapshot: NseMarketSnapshot
    ) -> tuple[list[StockFacts], list[dict[str, str]]]:
        facts: list[StockFacts] = []
        skipped: list[dict[str, str]] = []
        for i, meta in enumerate(stocks, 1):
            try:
                item = await self._facts_for(meta, snapshot)
            except Exception:
                logger.exception("Institutional screen failed for %s", meta.symbol)
                skipped.append({"symbol": meta.symbol, "reason": "error"})
                continue
            (facts if isinstance(item, StockFacts) else skipped).append(item)
            if i % 50 == 0:
                logger.info("Assembled %s/%s symbols", i, len(stocks))
        return facts, skipped

    async def _facts_for(self, meta: StockMeta, snapshot: NseMarketSnapshot) -> StockFacts | dict[str, str]:
        raw = await self._get_fundamentals(meta.symbol)
        if not raw:
            return {"symbol": meta.symbol, "reason": "no_fundamentals"}
        price_df, stale = await self._get_price_history(meta.symbol)
        vintage = self.cache.fetched_at(meta.symbol, "fundamentals")
        return build_stock_facts(
            meta, price_df, raw, vintage, self.fundamental_engine,
            price_stale=stale, snapshot=snapshot,
        )

    async def _get_price_history(self, symbol: str) -> tuple[pd.DataFrame, bool]:
        """(price frame, is_stale). Fresh cache, else Fyers, else the expired file on disk.

        A liquidity/history gate does not need today's bar, so a stale file beats
        failing closed when the Fyers token has lapsed; the vintage says so.
        """
        cached = self.cache.get(symbol, "price")
        if cached is not None and not cached.empty:
            return cached, False
        loop = asyncio.get_event_loop()
        df = await loop.run_in_executor(None, self.fyers.get_history, symbol)
        if df is not None and not df.empty:
            self.cache.put(symbol, "price", df, ttl_hours=self.cache.price_ttl())
            return df, False
        stale = self.cache.get_stale(symbol, "price")
        if stale is not None and not stale.empty:
            return stale, True
        return pd.DataFrame(), False

    async def _get_fundamentals(self, symbol: str) -> dict[str, Any]:
        cached = self.cache.get(symbol, "fundamentals")
        if cached:
            return cached
        fresh = await self.screener.fetch_fundamentals(symbol)
        if fresh:
            self.cache.put(symbol, "fundamentals", fresh, ttl_days=self.cache.fundamentals_ttl())
        return fresh or {}

    def _export(self, run: ScreenRun, output_dir: Path | None) -> Path:
        out_dir = output_dir or settings.output_path
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        codes = "".join(run.universes)
        return write_results_csv(run.results, out_dir / f"institutional_{run.preset}_{codes}_{stamp}.csv")


async def run_institutional_screen(
    preset: str,
    universe_codes: list[str],
    config: GateConfig | None = None,
    export_csv: bool = True,
) -> ScreenRun:
    return await InstitutionalScreenRunner().run(preset, universe_codes, config, export_csv=export_csv)
