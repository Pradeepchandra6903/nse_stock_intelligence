"""Institutional screen runner: assembly, cache reuse, CSV export (no network)."""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd
import pytest

from app.engines.institutional_screen import GateConfig
from app.engines.universe_loader import StockMeta
from app.services.institutional_screen_runner import (
    InstitutionalScreenRunner,
    build_stock_facts,
    liquidity_from_prices,
    write_results_csv,
)

RAW = {
    "symbol": "GOODCO",
    "sector": "Industrials",
    "ratios": {
        "stock_p/e": 30.0,
        "current_price": 100.0,
        "book_value": 20.0,
        "roe": 21.0,
        "roce": 26.0,
        "sales_growth_3y": 18.0,
        "profit_growth_3y": 22.0,
        "profit_growth_5y": 20.0,
        "profit_growth_ttm": 15.0,
        "roe_5y": 20.0,
        "fii_holding": 10.0,
        "dii_holding": 20.0,
        "fii_holding_change": 0.2,
        "dii_holding_change": 0.4,
        "fii_holding_change_3y": 1.0,
        "dii_holding_change_3y": 3.0,
    },
    "shareholding": {"promoters+": 55.0},
    "balance_sheet": [
        {"Unnamed: 0": "Equity Capital", "Mar 2026": 100},
        {"Unnamed: 0": "Reserves", "Mar 2026": 900},
        {"Unnamed: 0": "Borrowings\xa0+", "Mar 2026": 300},
    ],
    "cash_flow": [
        {"Unnamed: 0": "Cash from Operating Activity\xa0+", "Mar 2024": 50, "Mar 2025": 60, "Mar 2026": 70},
    ],
    "pnl": [
        {"Unnamed: 0": "Sales\xa0+", "Mar 2024": 500, "Mar 2025": 600, "Mar 2026": 700},
        {"Unnamed: 0": "Net Profit\xa0+", "Mar 2024": 50, "Mar 2025": 60, "Mar 2026": 70},
    ],
}


def _price_df(rows: int = 600, close: float = 100.0, volume: float = 500_000.0) -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=rows, freq="B")
    return pd.DataFrame({"date": dates, "close": close, "high": close, "low": close, "volume": volume})


def _meta(symbol: str = "GOODCO", sector: str = "Industrials") -> StockMeta:
    return StockMeta(symbol=symbol, fyers_symbol=f"NSE:{symbol}-EQ", name=symbol, sector=sector, universe_codes=["A"])


def test_liquidity_from_prices_uses_20_day_close_times_volume_and_row_count():
    avg_value, history_days, price_date = liquidity_from_prices(_price_df())
    assert avg_value == pytest.approx(100.0 * 500_000.0)
    assert history_days == 600
    assert price_date == str(pd.date_range("2024-01-01", periods=600, freq="B")[-1].date())


def test_liquidity_from_prices_handles_missing_data():
    assert liquidity_from_prices(None) == (None, None, None)
    assert liquidity_from_prices(pd.DataFrame()) == (None, None, None)


def test_build_stock_facts_combines_meta_prices_and_parsed_fundamentals():
    facts = build_stock_facts(_meta(), _price_df(), RAW, fundamentals_vintage="2026-09-30T10:00:00")
    assert facts.symbol == "GOODCO"
    assert facts.sector == "Industrials"
    assert facts.avg_daily_value == pytest.approx(5e7)
    assert facts.history_days == 600
    assert facts.fundamentals["pb"] == pytest.approx(5.0)
    assert facts.fundamentals["debt_to_equity_calc"] == pytest.approx(0.3)
    assert facts.fundamentals["institutional_holding_change_3y"] == pytest.approx(4.0)
    assert facts.data_vintage.startswith("fundamentals=2026-09-30")
    assert "price=" in facts.data_vintage


def test_build_stock_facts_falls_back_to_screener_sector_when_meta_sector_blank():
    facts = build_stock_facts(_meta(sector=""), _price_df(), RAW, fundamentals_vintage=None)
    assert facts.sector == "Industrials"


class FakeCache:
    def __init__(
        self,
        price: pd.DataFrame | None,
        fundamentals: dict | None,
        fetched: str | None,
        stale_price: pd.DataFrame | None = None,
    ):
        self._price = price
        self._fund = fundamentals
        self._fetched = fetched
        self._stale_price = stale_price
        self.puts: list[tuple[str, str]] = []

    def get(self, symbol: str, dataset: str):
        return self._price if dataset == "price" else self._fund

    def get_stale(self, symbol: str, dataset: str):
        return self._stale_price if dataset == "price" else self._fund

    def put(self, symbol: str, dataset: str, data, ttl_hours=None, ttl_days=None):
        self.puts.append((symbol, dataset))

    def fetched_at(self, symbol: str, dataset: str):
        return self._fetched if dataset == "fundamentals" else None

    def price_ttl(self):
        return 24

    def fundamentals_ttl(self):
        return 15


class FakeFyers:
    def __init__(self):
        self.calls = 0

    def get_history(self, symbol: str, days: int = 730):
        self.calls += 1
        return _price_df()


class FakeScreener:
    def __init__(self):
        self.calls = 0

    async def fetch_fundamentals(self, symbol: str):
        self.calls += 1
        return RAW


class FakeNse:
    async def get_market_snapshot(self):
        from app.integrations.nse_snapshot import NseMarketSnapshot

        return NseMarketSnapshot.empty()


class FakeUniverse:
    def __init__(self, metas: list[StockMeta]):
        self._metas = metas

    def load(self, codes: list[str]) -> list[StockMeta]:
        return self._metas


def _runner(cache: FakeCache, metas: list[StockMeta] | None = None) -> InstitutionalScreenRunner:
    return InstitutionalScreenRunner(
        cache=cache,
        fyers=FakeFyers(),
        screener=FakeScreener(),
        universe_loader=FakeUniverse(metas or [_meta()]),
        nse=FakeNse(),
    )


@pytest.mark.asyncio
async def test_run_uses_fresh_caches_without_network(tmp_path: Path):
    cache = FakeCache(_price_df(), RAW, "2026-09-30T10:00:00")
    runner = _runner(cache)
    run = await runner.run("garp", ["A"], output_dir=tmp_path)
    assert runner.fyers.calls == 0
    assert runner.screener.calls == 0
    assert cache.puts == []
    assert run.preset == "garp"
    assert run.universes == ["A"]
    assert len(run.results) == 1
    assert run.results[0].eligible is True
    assert run.results[0].data_vintage.startswith("fundamentals=2026-09-30")


@pytest.mark.asyncio
async def test_run_fetches_and_caches_when_cache_is_cold(tmp_path: Path):
    cache = FakeCache(None, None, None)
    runner = _runner(cache)
    await runner.run("garp", ["A"], output_dir=tmp_path)
    assert runner.fyers.calls == 1
    assert runner.screener.calls == 1
    assert ("GOODCO", "price") in cache.puts
    assert ("GOODCO", "fundamentals") in cache.puts


@pytest.mark.asyncio
async def test_run_falls_back_to_stale_price_file_when_refresh_fails(tmp_path: Path):
    class DeadFyers(FakeFyers):
        def get_history(self, symbol: str, days: int = 730):
            self.calls += 1
            return pd.DataFrame()

    stale = _price_df(rows=600)
    cache = FakeCache(None, RAW, "2026-09-30T10:00:00", stale_price=stale)
    runner = InstitutionalScreenRunner(
        cache=cache, fyers=DeadFyers(), screener=FakeScreener(),
        universe_loader=FakeUniverse([_meta()]), nse=FakeNse(),
    )
    run = await runner.run("garp", ["A"], output_dir=tmp_path)
    assert runner.fyers.calls == 1
    assert ("GOODCO", "price") not in cache.puts
    outcome = run.results[0]
    assert outcome.gates["liquidity_min"] is True and outcome.gates["history_min"] is True
    assert "price=" in outcome.data_vintage and "stale" in outcome.data_vintage


@pytest.mark.asyncio
async def test_run_reports_symbols_without_fundamentals_as_skipped(tmp_path: Path):
    class EmptyScreener(FakeScreener):
        async def fetch_fundamentals(self, symbol: str):
            return {}

    runner = InstitutionalScreenRunner(
        cache=FakeCache(_price_df(), None, None),
        fyers=FakeFyers(),
        screener=EmptyScreener(),
        universe_loader=FakeUniverse([_meta("NODATA")]),
        nse=FakeNse(),
    )
    run = await runner.run("garp", ["A"], output_dir=tmp_path)
    assert run.results == []
    assert run.skipped == [{"symbol": "NODATA", "reason": "no_fundamentals"}]


@pytest.mark.asyncio
async def test_run_writes_detailed_csv(tmp_path: Path):
    metas = [_meta("GOODCO"), _meta("BANKCO", "Financial Services")]
    runner = _runner(FakeCache(_price_df(), RAW, "2026-09-30T10:00:00"), metas)
    run = await runner.run("garp", ["A"], config=GateConfig(min_sector_peers=1), output_dir=tmp_path)
    assert run.csv_path is not None and run.csv_path.exists()
    with run.csv_path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    first = rows[0]
    for col in ("symbol", "sector", "preset", "eligible", "rank", "score", "scoring_scope",
                "failed_gates", "waived_gates", "missing_fields", "data_vintage"):
        assert col in first
    assert first["preset"] == "garp"
    assert "score_growth" in first and "score_valuation" in first
    assert "raw_pe" in first and first["raw_pe"] == "30.0"
    bank = next(r for r in rows if r["symbol"] == "BANKCO")
    assert "debt_to_equity_max" in bank["waived_gates"]


def test_write_results_csv_handles_empty_results(tmp_path: Path):
    path = write_results_csv([], tmp_path / "empty.csv")
    assert path.exists()
    with path.open(encoding="utf-8") as fh:
        header = fh.readline().strip().split(",")
    assert header[:3] == ["symbol", "sector", "preset"]
