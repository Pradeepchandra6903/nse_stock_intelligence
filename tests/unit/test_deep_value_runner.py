"""Tests for the deep-value screen runner assembly logic."""

from __future__ import annotations

import pandas as pd
import pytest

from app.services.deep_value_runner import build_screen_input

RAW_FUNDAMENTALS = {
    "symbol": "GOODCO",
    "ratios": {"stock_p/e": 18.0},
    "quarterly": [
        {"Unnamed: 0": "Sales\u00a0+", "Mar 2025": "3010", "Mar 2026": "3184"},
        {"Unnamed: 0": "Net Profit\u00a0+", "Mar 2025": "400", "Mar 2026": "500"},
    ],
    "shareholding_history": [
        {"Unnamed: 0": "FIIs+", "Sep 2025": "7.50", "Dec 2025": "8.00", "Mar 2026": "8.19"},
        {"Unnamed: 0": "DIIs+", "Sep 2025": "9.00", "Dec 2025": "9.10", "Mar 2026": "9.28"},
    ],
    "company_id": 27,
}

PARSED_FUNDAMENTALS = {"revenue_cagr_3y": 15.0, "pat_cagr_3y": 18.0, "roce": 22.0, "pe": 18.0}


def _price_df() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=300, freq="B")
    highs = [100.0] * 299 + [70.0]
    closes = [95.0] * 299 + [70.0]
    return pd.DataFrame({"date": dates, "high": highs, "close": closes})


def test_build_screen_input_assembles_all_fields():
    data = build_screen_input(
        symbol="GOODCO",
        price_df=_price_df(),
        raw_fundamentals=RAW_FUNDAMENTALS,
        parsed_fundamentals=PARSED_FUNDAMENTALS,
        pe_history=[20.0, 25.0, 30.0],
    )
    assert data is not None
    assert data.symbol == "GOODCO"
    assert data.current_price == pytest.approx(70.0)  # last close
    assert data.period_high == pytest.approx(100.0)  # max high in window
    assert data.price_date == "2025-02-21"  # 300th business day from 2024-01-01
    assert data.period_high_date == "2024-01-01"  # first bar holds the 100.0 high
    assert data.current_pe == pytest.approx(18.0)  # from ratios
    assert data.historical_pe == [20.0, 25.0, 30.0]
    assert len(data.quarterly_rows) == 2
    assert len(data.shareholding_rows) == 2
    assert data.fundamentals == PARSED_FUNDAMENTALS


def test_build_screen_input_none_without_price_data():
    assert (
        build_screen_input(
            symbol="NOPRICE",
            price_df=pd.DataFrame(),
            raw_fundamentals=RAW_FUNDAMENTALS,
            parsed_fundamentals=PARSED_FUNDAMENTALS,
            pe_history=[],
        )
        is None
    )


def test_build_screen_input_survives_empty_fundamentals():
    data = build_screen_input(
        symbol="BARE",
        price_df=_price_df(),
        raw_fundamentals={},
        parsed_fundamentals={},
        pe_history=[],
    )
    assert data is not None
    assert data.current_pe is None
    assert data.quarterly_rows == []
    assert data.shareholding_rows == []
