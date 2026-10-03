"""Tests for ScreenerClient history extraction (shareholding quarters + PE chart)."""

from __future__ import annotations

import pytest

from app.integrations.screener_client import ScreenerClient, pe_series_from_chart

# Mirrors Screener's real shareholding section (verified live 2026-07-03):
# first header cell empty, then quarter columns; row labels carry a "+" suffix.
SHAREHOLDING_HTML = """
<html><body>
<section id="shareholding">
  <h2>Shareholding Pattern</h2>
  <table>
    <tr><th></th><th>Sep 2025</th><th>Dec 2025</th><th>Mar 2026</th></tr>
    <tr><td>Promoters+</td><td>75.00%</td><td>75.00%</td><td>75.00%</td></tr>
    <tr><td>FIIs+</td><td>7.50%</td><td>8.00%</td><td>8.19%</td></tr>
    <tr><td>DIIs+</td><td>9.00%</td><td>9.10%</td><td>9.28%</td></tr>
    <tr><td>Public+</td><td>8.50%</td><td>7.90%</td><td>7.53%</td></tr>
  </table>
</section>
<div data-company-id="27"></div>
</body></html>
"""

# Mirrors /api/company/{id}/chart/?q=Price+to+Earning-Median+PE-EPS&days=1825
CHART_PAYLOAD = {
    "datasets": [
        {"metric": "Price to Earning", "values": [["2026-07-01", 96.1], ["2026-07-03", 96.7]]},
        {"metric": "Median PE", "values": [["2021-07-03", "95.8"], ["2026-07-03", "95.8"]]},
        {"metric": "EPS", "values": [["2026-05-08", 71.89]]},
    ]
}


def test_extract_shareholding_history_keeps_all_quarters():
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(SHAREHOLDING_HTML, "lxml")
    rows = ScreenerClient()._extract_shareholding_history(soup)

    fii_row = next(r for r in rows if r["Unnamed: 0"].startswith("FIIs"))
    assert fii_row["Sep 2025"] == "7.50"
    assert fii_row["Dec 2025"] == "8.00"
    assert fii_row["Mar 2026"] == "8.19"


def test_extract_shareholding_history_format_feeds_screen_engine():
    """The extracted rows must plug directly into the deep-value screen."""
    from bs4 import BeautifulSoup

    from app.engines.deep_value_screen import is_institutional_holding_rising

    soup = BeautifulSoup(SHAREHOLDING_HTML, "lxml")
    rows = ScreenerClient()._extract_shareholding_history(soup)
    # FII+DII: 16.50 -> 17.10 -> 17.47 = rising over 2 quarters
    assert is_institutional_holding_rising(rows, quarters=2)


def test_extract_shareholding_history_missing_section_is_empty():
    from bs4 import BeautifulSoup

    soup = BeautifulSoup("<html><body></body></html>", "lxml")
    assert ScreenerClient()._extract_shareholding_history(soup) == []


def test_extract_company_id():
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(SHAREHOLDING_HTML, "lxml")
    assert ScreenerClient()._extract_company_id(soup) == 27


def test_pe_series_from_chart():
    assert pe_series_from_chart(CHART_PAYLOAD) == pytest.approx([96.1, 96.7])


def test_pe_series_from_chart_empty_payload():
    assert pe_series_from_chart({}) == []
    assert pe_series_from_chart({"datasets": []}) == []


def test_screener_slug_matches_the_live_company_path():
    client = ScreenerClient()
    assert client._screener_slug("M&M") == "M&M"
    assert client._screener_slug("M&MFIN") == "M&MFIN"
    assert client._screener_slug("NAM-INDIA") == "NAM-INDIA"
    assert client._screener_slug("HEG") == "HEGAM"
