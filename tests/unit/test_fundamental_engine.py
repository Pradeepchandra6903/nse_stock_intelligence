"""FundamentalEngine: extended Screener ratios and the P/B correction."""

from __future__ import annotations

import math

import pytest

from app.engines.fundamental_engine import FundamentalEngine

RATIOS = {
    "market_cap": 1580194.0,
    "current_price": 1168.0,
    "high_price": 1612.0,
    "low_price": 1161.0,
    "stock_p/e": 21.2,
    "book_value": 668.0,
    "dividend_yield": 0.51,
    "roce": 10.3,
    "roe": 8.91,
    "face_value": 10.0,
    "sales_growth_ttm": 15.0,
    "sales_growth_3y": 6.0,
    "sales_growth_5y": 18.0,
    "sales_growth_10y": 15.0,
    "profit_growth_ttm": 0.0,
    "profit_growth_3y": 5.0,
    "profit_growth_5y": 12.0,
    "profit_growth_10y": 10.0,
    "price_cagr_1y": -15.0,
    "price_cagr_3y": 0.0,
    "price_cagr_5y": 0.0,
    "roe_3y": 9.0,
    "roe_5y": 9.0,
    "roe_10y": 9.0,
    "fii_holding": 17.19,
    "dii_holding": 21.1,
    "promoter_holding": 50.48,
    "fii_holding_change": -1.48,
    "dii_holding_change": 0.64,
    "promoter_holding_change": 0.48,
    "fii_holding_change_3y": -3.82,
    "dii_holding_change_3y": 4.4,
}


def _parse(ratios: dict) -> dict[str, float]:
    return FundamentalEngine().parse({"ratios": ratios, "shareholding": {"promoters+": 50.48}})


def test_pb_is_price_over_book_value_not_raw_book_value():
    out = _parse(RATIOS)
    assert out["pb"] == pytest.approx(1168.0 / 668.0, rel=1e-3)


def test_pb_missing_when_price_or_book_value_absent():
    out = _parse({"stock_p/e": 21.2, "book_value": 668.0})
    assert "pb" not in out
    out = _parse({"stock_p/e": 21.2, "current_price": 1168.0, "book_value": 0.0})
    assert "pb" not in out


def test_explicit_price_to_book_key_wins_over_computed():
    out = _parse({**RATIOS, "price_to_book": 1.9})
    assert out["pb"] == 1.9


def test_extended_market_and_growth_fields_are_exposed():
    out = _parse(RATIOS)
    assert out["market_cap"] == 1580194.0
    assert out["current_price"] == 1168.0
    assert out["book_value"] == 668.0
    assert out["sales_growth_3y"] == 6.0
    assert out["sales_growth_5y"] == 18.0
    assert out["sales_growth_ttm"] == 15.0
    assert out["profit_growth_3y"] == 5.0
    assert out["profit_growth_ttm"] == 0.0
    assert out["price_cagr_1y"] == -15.0
    assert out["roe_3y"] == 9.0
    assert out["roe_5y"] == 9.0


def test_holding_change_fields_are_exposed():
    out = _parse(RATIOS)
    assert out["fii_holding"] == 17.19
    assert out["dii_holding"] == 21.1
    assert out["fii_holding_change"] == -1.48
    assert out["dii_holding_change"] == 0.64
    assert out["promoter_holding_change"] == 0.48
    assert out["fii_holding_change_3y"] == -3.82
    assert out["dii_holding_change_3y"] == 4.4
    assert out["institutional_holding"] == pytest.approx(38.29)
    assert out["institutional_holding_change"] == pytest.approx(-0.84)
    assert out["institutional_holding_change_3y"] == pytest.approx(0.58)


def test_headline_roe_is_not_confused_with_roe_history():
    out = _parse({"roe": None, "roe_3y": 9.0, "roe_10y": 12.0})
    assert "roe" not in out or math.isnan(out.get("roe", float("nan")))
    assert out["roe_3y"] == 9.0


def test_debt_to_equity_computed_from_balance_sheet():
    bs = [
        {"Unnamed: 0": "Equity Capital", "Mar 2025": 13532, "Mar 2026": 13532},
        {"Unnamed: 0": "Reserves", "Mar 2025": 800000, "Mar 2026": 890498},
        {"Unnamed: 0": "Borrowings\xa0+", "Mar 2025": 350000, "Mar 2026": 402962},
    ]
    out = FundamentalEngine().parse({"ratios": {}, "balance_sheet": bs})
    assert out["shareholder_equity"] == 13532 + 890498
    assert out["debt_to_equity_calc"] == pytest.approx(402962 / (13532 + 890498), rel=1e-4)


def test_debt_to_equity_calc_absent_without_borrowings_or_equity():
    bs = [{"Unnamed: 0": "Reserves", "Mar 2026": 890498}]
    out = FundamentalEngine().parse({"ratios": {}, "balance_sheet": bs})
    assert "debt_to_equity_calc" not in out


def test_missing_extended_fields_are_simply_absent():
    out = _parse({"stock_p/e": 21.2, "roe": 8.91})
    for key in ("market_cap", "sales_growth_3y", "fii_holding_change", "institutional_holding"):
        assert key not in out
