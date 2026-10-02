"""Tests for the deep-value institutional screen (Nifty 100 + Midcap 150)."""

from __future__ import annotations

import pandas as pd
import pytest

from app.engines.deep_value_screen import (
    ScreenInput,
    fii_dii_combined_series,
    has_future_scope,
    has_positive_yoy_quarter,
    is_corrected_from_high,
    is_institutional_holding_rising,
    is_pe_attractive,
    latest_quarter_yoy,
    median_pe,
    pct_below_high,
    period_high_from_history,
    screen_stock,
)


def test_pct_below_high_basic():
    assert pct_below_high(current_price=70.0, period_high=100.0) == pytest.approx(30.0)


def test_pct_below_high_at_the_high_is_zero():
    assert pct_below_high(current_price=100.0, period_high=100.0) == pytest.approx(0.0)


def test_pct_below_high_deep_correction():
    assert pct_below_high(current_price=50.0, period_high=200.0) == pytest.approx(75.0)


def test_pct_below_high_rejects_invalid_high():
    with pytest.raises(ValueError):
        pct_below_high(current_price=50.0, period_high=0.0)


def test_is_corrected_from_high_passes_at_threshold():
    # exactly 30% down should pass a 30% minimum correction requirement
    assert is_corrected_from_high(current_price=70.0, period_high=100.0, min_correction_pct=30.0)


def test_is_corrected_from_high_fails_when_too_shallow():
    # only 20% down fails a 30% requirement
    assert not is_corrected_from_high(
        current_price=80.0, period_high=100.0, min_correction_pct=30.0
    )


# --- Step 2: quarterly YoY growth (Screener cache format) ---

# Mirrors data/cache/fundamentals/{SYMBOL}.json "quarterly" — row label in
# "Unnamed: 0" (with \xa0), quarter columns as "Mon YYYY" strings.
QUARTERLY_ROWS = [
    {
        "Unnamed: 0": "Sales\u00a0+",
        "Mar 2025": "3010",
        "Jun 2025": "3175",
        "Mar 2026": "3184",
    },
    {
        "Unnamed: 0": "Net Profit\u00a0+",
        "Mar 2025": "400",
        "Jun 2025": "300",
        "Mar 2026": "500",
    },
]


def test_latest_quarter_yoy_sales():
    # latest = Mar 2026 (3184) vs Mar 2025 (3010) → ~+5.78%
    growth = latest_quarter_yoy(QUARTERLY_ROWS, "Sales")
    assert growth == pytest.approx((3184 - 3010) / 3010 * 100, rel=1e-3)


def test_latest_quarter_yoy_net_profit():
    growth = latest_quarter_yoy(QUARTERLY_ROWS, "Net Profit")
    assert growth == pytest.approx(25.0)


def test_latest_quarter_yoy_missing_row_returns_none():
    assert latest_quarter_yoy(QUARTERLY_ROWS, "EPS in Rs") is None


def test_latest_quarter_yoy_missing_prior_year_returns_none():
    rows = [{"Unnamed: 0": "Sales\u00a0+", "Jun 2025": "100", "Mar 2026": "120"}]
    assert latest_quarter_yoy(rows, "Sales") is None


def test_has_positive_yoy_quarter_requires_both_sales_and_profit():
    assert has_positive_yoy_quarter(QUARTERLY_ROWS)


def test_has_positive_yoy_quarter_fails_on_profit_decline():
    rows = [
        {"Unnamed: 0": "Sales\u00a0+", "Mar 2025": "100", "Mar 2026": "110"},
        {"Unnamed: 0": "Net Profit\u00a0+", "Mar 2025": "50", "Mar 2026": "40"},
    ]
    assert not has_positive_yoy_quarter(rows)


def test_has_positive_yoy_quarter_fails_on_missing_data():
    assert not has_positive_yoy_quarter([])


# --- Step 3: institutional (FII + DII) shareholding trend ---

# Target format for multi-quarter shareholding history (rows like the
# quarterly table: label under "Unnamed: 0", quarter columns "Mon YYYY").
SHAREHOLDING_ROWS = [
    {
        "Unnamed: 0": "FIIs\u00a0+",
        "Sep 2025": "7.50",
        "Dec 2025": "8.00",
        "Mar 2026": "8.19",
    },
    {
        "Unnamed: 0": "DIIs\u00a0+",
        "Sep 2025": "9.00",
        "Dec 2025": "9.10",
        "Mar 2026": "9.28",
    },
]


def test_fii_dii_combined_series_sums_by_quarter():
    series = fii_dii_combined_series(SHAREHOLDING_ROWS)
    assert series == pytest.approx([16.50, 17.10, 17.47])


def test_fii_dii_combined_series_missing_rows_is_empty():
    assert fii_dii_combined_series([]) == []


def test_institutional_rising_over_two_quarters():
    # 16.50 -> 17.10 -> 17.47: rising in each of the last 2 quarter steps
    assert is_institutional_holding_rising(SHAREHOLDING_ROWS, quarters=2)


def test_institutional_not_rising_when_latest_dips():
    rows = [
        {"Unnamed: 0": "FIIs\u00a0+", "Sep 2025": "8.0", "Dec 2025": "9.0", "Mar 2026": "8.5"},
        {"Unnamed: 0": "DIIs\u00a0+", "Sep 2025": "9.0", "Dec 2025": "9.0", "Mar 2026": "9.0"},
    ]
    assert not is_institutional_holding_rising(rows, quarters=2)


def test_institutional_rising_fails_with_insufficient_history():
    rows = [
        {"Unnamed: 0": "FIIs\u00a0+", "Mar 2026": "8.19"},
        {"Unnamed: 0": "DIIs\u00a0+", "Mar 2026": "9.28"},
    ]
    assert not is_institutional_holding_rising(rows, quarters=2)


# --- Step 4: current PE vs historical median PE ---


def test_median_pe_odd_count():
    assert median_pe([10.0, 30.0, 20.0]) == pytest.approx(20.0)


def test_median_pe_even_count():
    assert median_pe([10.0, 20.0, 30.0, 40.0]) == pytest.approx(25.0)


def test_median_pe_ignores_non_positive_values():
    # zero / negative PE (loss quarters) must not distort the median
    assert median_pe([-5.0, 0.0, 10.0, 20.0, 30.0]) == pytest.approx(20.0)


def test_median_pe_empty_returns_none():
    assert median_pe([]) is None
    assert median_pe([-1.0, 0.0]) is None


def test_is_pe_attractive_below_median():
    assert is_pe_attractive(current_pe=18.0, historical_pe=[20.0, 25.0, 30.0])


def test_is_pe_attractive_fails_at_or_above_median():
    assert not is_pe_attractive(current_pe=25.0, historical_pe=[20.0, 25.0, 30.0])
    assert not is_pe_attractive(current_pe=28.0, historical_pe=[20.0, 25.0, 30.0])


def test_is_pe_attractive_fails_without_data():
    assert not is_pe_attractive(current_pe=10.0, historical_pe=[])
    assert not is_pe_attractive(current_pe=None, historical_pe=[20.0, 25.0])


# --- Step 5: future-scope proxy (growth CAGR + ROCE) ---
# Field names match FundamentalEngine.parse() output.

GOOD_FUNDAMENTALS = {"revenue_cagr_3y": 15.0, "pat_cagr_3y": 18.0, "roce": 22.0}


def test_future_scope_passes_on_strong_growth_and_roce():
    assert has_future_scope(GOOD_FUNDAMENTALS)


def test_future_scope_fails_on_weak_revenue_growth():
    assert not has_future_scope({**GOOD_FUNDAMENTALS, "revenue_cagr_3y": 4.0})


def test_future_scope_fails_on_weak_pat_growth():
    assert not has_future_scope({**GOOD_FUNDAMENTALS, "pat_cagr_3y": 2.0})


def test_future_scope_fails_on_low_roce():
    assert not has_future_scope({**GOOD_FUNDAMENTALS, "roce": 8.0})


def test_future_scope_fails_on_missing_fields():
    assert not has_future_scope({})
    assert not has_future_scope({"revenue_cagr_3y": 15.0, "pat_cagr_3y": 18.0})


def test_future_scope_custom_thresholds():
    modest = {"revenue_cagr_3y": 8.0, "pat_cagr_3y": 9.0, "roce": 12.0}
    assert not has_future_scope(modest)
    assert has_future_scope(modest, min_revenue_cagr=5.0, min_pat_cagr=5.0, min_roce=10.0)


# --- Step 6: combined screen_stock() ---


def _passing_input() -> ScreenInput:
    return ScreenInput(
        symbol="GOODCO",
        current_price=70.0,
        period_high=100.0,  # 30% corrected
        current_pe=18.0,
        historical_pe=[20.0, 25.0, 30.0],  # median 25 > 18
        quarterly_rows=QUARTERLY_ROWS,  # sales & profit YoY positive
        shareholding_rows=SHAREHOLDING_ROWS,  # FII+DII rising 2 quarters
        fundamentals=GOOD_FUNDAMENTALS,  # growth + ROCE proxy
    )


def test_screen_stock_reports_correction_pct():
    result = screen_stock(_passing_input())
    assert result.correction_pct == pytest.approx(30.0)

    data = _passing_input()
    data.current_price = 90.0
    assert screen_stock(data).correction_pct == pytest.approx(10.0)


def test_screen_stock_carries_price_context():
    data = _passing_input()
    data.price_date = "2026-07-03"
    data.period_high_date = "2026-05-27"
    result = screen_stock(data)
    assert result.current_price == pytest.approx(70.0)
    assert result.period_high == pytest.approx(100.0)
    assert result.price_date == "2026-07-03"
    assert result.period_high_date == "2026-05-27"


def test_screen_result_passed_criteria_property():
    data = _passing_input()
    data.historical_pe = []  # fails pe_attractive only
    result = screen_stock(data)
    assert "pe_attractive" in result.failed_criteria
    assert set(result.passed_criteria) == {
        "corrected_from_high", "quarterly_growth", "institutional_rising", "future_scope",
    }


def test_screen_stock_all_criteria_pass():
    result = screen_stock(_passing_input())
    assert result.passed
    assert result.criteria == {
        "corrected_from_high": True,
        "pe_attractive": True,
        "quarterly_growth": True,
        "institutional_rising": True,
        "future_scope": True,
    }
    assert result.failed_criteria == []


def test_screen_stock_fails_and_names_the_reason():
    data = _passing_input()
    data.current_price = 90.0  # only 10% off the high
    result = screen_stock(data)
    assert not result.passed
    assert result.failed_criteria == ["corrected_from_high"]
    assert result.criteria["pe_attractive"] is True


def test_screen_stock_missing_data_fails_closed():
    data = _passing_input()
    data.historical_pe = []
    data.shareholding_rows = []
    result = screen_stock(data)
    assert not result.passed
    assert "pe_attractive" in result.failed_criteria
    assert "institutional_rising" in result.failed_criteria


def test_screen_stock_relaxed_correction_threshold():
    data = _passing_input()
    data.current_price = 74.0  # 26% off the high: fails 30%, passes 25%
    assert not screen_stock(data).passed
    assert screen_stock(data, min_correction_pct=25.0).passed


def test_screen_stock_required_criteria_four_of_five():
    data = _passing_input()
    data.historical_pe = []  # kills pe_attractive → 4 of 5 remain
    assert not screen_stock(data).passed
    result = screen_stock(data, required_criteria=4)
    assert result.passed
    assert result.failed_criteria == ["pe_attractive"]


def test_screen_stock_required_criteria_still_fails_below_count():
    data = _passing_input()
    data.historical_pe = []
    data.shareholding_rows = []  # only 3 of 5 pass now
    assert not screen_stock(data, required_criteria=4).passed


# --- Step 8: 5-year high from OHLCV history ---


def _price_df(dates: list[str], highs: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime(dates), "high": highs})


def test_period_high_uses_max_high_within_window():
    df = _price_df(
        ["2022-01-03", "2024-06-14", "2026-07-01"],
        [150.0, 220.0, 180.0],
    )
    assert period_high_from_history(df, years=5) == pytest.approx(220.0)


def test_period_high_ignores_bars_older_than_window():
    # 300 high is ~6 years before the latest bar → outside a 5y window
    df = _price_df(
        ["2020-06-01", "2023-05-10", "2026-07-01"],
        [300.0, 210.0, 180.0],
    )
    assert period_high_from_history(df, years=5) == pytest.approx(210.0)


def test_period_high_empty_df_returns_none():
    assert period_high_from_history(pd.DataFrame(), years=5) is None
    assert period_high_from_history(None, years=5) is None
