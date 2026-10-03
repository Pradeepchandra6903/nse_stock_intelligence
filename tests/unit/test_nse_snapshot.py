"""Pure parsers for the daily NSE market snapshot."""

from __future__ import annotations

from datetime import date

import pandas as pd

from app.integrations.nse_snapshot import (
    ban_symbols,
    build_snapshot,
    delivery_pct_by_symbol,
    india_vix_summary,
    net_shares_by_symbol,
    oi_change_pct_by_symbol,
    participant_oi_nets,
    result_filings_by_symbol,
    session_candidates,
)


def test_delivery_pct_keeps_eq_series_and_ignores_header_spaces():
    # arrange
    frame = pd.DataFrame(
        {
            "SYMBOL": ["SBIN", "SBIN", "RELIANCE"],
            "SERIES": ["BE", "EQ", "EQ"],
            "DELIV_PER": ["12.5", "48.2", "33.0"],
        }
    )
    spaced = pd.DataFrame(
        {
            "SYMBOL ": ["TCS"],
            " SERIES": ["EQ"],
            "DELIV_PER ": ["55.5%"],
        }
    )

    # act
    parsed = delivery_pct_by_symbol(frame)
    parsed_spaced = delivery_pct_by_symbol(spaced)

    # assert
    assert parsed == {"SBIN": 48.2, "RELIANCE": 33.0}
    assert parsed_spaced == {"TCS": 55.5}
    assert delivery_pct_by_symbol(pd.DataFrame()) == {}


def test_ban_symbols_normalizes_a_frame_and_a_symbol_list():
    # arrange
    frame = pd.DataFrame({"S.No.": [1, 2], "Symbol": [" rblbank ", "IDEA"]})

    # act
    from_frame = ban_symbols(frame)
    from_list = ban_symbols(["BIOCON", " bandhanbnk ", ""])

    # assert
    assert from_frame == {"RBLBANK", "IDEA"}
    assert from_list == {"BIOCON", "BANDHANBNK"}
    assert ban_symbols([]) == set()


def test_oi_change_uses_nearest_stock_future_and_skips_missing_contracts():
    # arrange
    today = pd.DataFrame(
        {
            "INSTRUMENT": ["FUTSTK", "FUTSTK", "FUTSTK", "FUTIDX", "STF"],
            "SYMBOL": ["SBIN", "SBIN", "RELIANCE", "NIFTY", "TCS"],
            "EXPIRY_DT": ["2026-10-29", "2026-11-26", "29-Oct-2026", "2026-10-29", "2026-10-29"],
            "OPEN_INT": [110, 999, 50, 1000, 80],
        }
    )
    prior = pd.DataFrame(
        {
            "FinInstrmTp": ["STF", "STF", "STF"],
            "TckrSymb": ["SBIN", "RELIANCE", "INFY"],
            "XpryDt": ["2026-10-29", "2026-10-29", "2026-10-29"],
            "OpnIntrst": [100, 0, 40],
        }
    )

    # act
    change = oi_change_pct_by_symbol(today, prior, date(2026, 10, 3))

    # assert — farther SBIN expiry ignored; zero prior OI and names with no pair stay absent
    assert change == {"SBIN": 10.0}
    assert "RELIANCE" not in change
    assert "TCS" not in change
    assert "NIFTY" not in change
    assert "INFY" not in change


def test_deals_short_participant_vix_and_filings_parse_market_frames():
    # arrange
    deals = pd.DataFrame(
        {
            "Symbol": ["SBIN", "SBIN", "TCS"],
            "Buy/Sell": ["BUY", "SELL", "BUY"],
            "Quantity Traded": ["1000", "400", "50"],
        }
    )
    participants = pd.DataFrame(
        {
            "Client Type": ["FII", "DII", "Pro", "Client", "TOTAL"],
            "Total Long Contracts": [100, 80, 40, 200, 420],
            "Total Short Contracts": [60, 50, 70, 180, 360],
        }
    )
    vix = pd.DataFrame(
        {"TIMESTAMP": ["01-Sep-2026", "30-Sep-2026"], "CLOSE_INDEX_VAL": [12.0, 15.0]}
    )
    filings = pd.DataFrame({"symbol": ["SBIN", "SBIN"], "period": ["Q1", "Q2"]})

    # act / assert
    assert net_shares_by_symbol(deals) == {"SBIN": 600.0, "TCS": 50.0}
    assert net_shares_by_symbol(pd.DataFrame()) == {}
    assert participant_oi_nets(participants) == {"fii": 40.0, "dii": 30.0, "pro": -30.0, "client": 20.0}
    assert india_vix_summary(vix) == (15.0, 25.0)
    assert result_filings_by_symbol(filings) == {"SBIN": "Q2"}


def test_build_snapshot_joins_frames_and_round_trips_through_dict():
    cash = pd.DataFrame(
        {"SYMBOL": ["SBIN"], "SERIES": ["EQ"], "DELIV_PER": ["48.2"], "DELIV_QTY": ["1000"]}
    )
    snap = build_snapshot(
        trade_date="03-10-2026",
        cash=cash,
        ban=[" rblbank "],
        flows=pd.DataFrame({"category": ["FPI"], "netValue": ["12.5"]}),
    )
    assert snap.delivery_pct == {"SBIN": 48.2}
    assert snap.delivery_qty == {"SBIN": 1000.0}
    assert snap.ban_symbols == ["RBLBANK"]
    assert snap.fii_net_30d == 12.5
    assert snap.symbol_view("SBIN")["delivery_pct"] == 48.2
    restored = type(snap).from_dict(snap.to_dict())
    assert restored.fresh is False
    assert restored.ban_symbols == ["RBLBANK"]
    assert restored.delivery_pct == {"SBIN": 48.2}


def test_session_candidates_walk_back_five_calendar_days():
    days = session_candidates(date(2026, 10, 3), lookback=5)
    assert days[0] == "03-10-2026"
    assert days[-1] == "28-09-2026"
    assert len(days) == 6
