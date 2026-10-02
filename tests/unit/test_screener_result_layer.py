"""Standalone fallback when a consolidated Screener page has labels but no years."""

from __future__ import annotations

from app.integrations.screener_client import ScreenerClient
from app.integrations.screener_result_layer import apply_standalone_layer, needs_standalone_layer

LABEL_ONLY_HTML = """
<html><body>
<section id="profit-loss"><h2>Profit &amp; Loss</h2>
<table>
  <tr><th></th></tr>
  <tr><td>Sales+</td></tr>
  <tr><td>Expenses+</td></tr>
</table>
</section>
<ul id="top-ratios">
  <li><span class="name">Stock P/E</span><span class="value"><span class="number"></span></span></li>
  <li><span class="name">ROE</span><span class="value"><span class="number"></span></span></li>
</ul>
</body></html>
"""

FULL_HTML = """
<html><body>
<section id="profit-loss"><h2>Profit &amp; Loss</h2>
<table>
  <tr><th></th><th>Mar 2025</th><th>Mar 2026</th><th>TTM</th></tr>
  <tr><td>Sales+</td><td>4,935</td><td>5,247</td><td>5,351</td></tr>
  <tr><td>Net Profit+</td><td>700</td><td>800</td><td>820</td></tr>
</table>
</section>
<ul id="top-ratios">
  <li><span class="name">Stock P/E</span><span class="value"><span class="number">52.3</span></span></li>
  <li><span class="name">ROE</span><span class="value"><span class="number">54.3</span></span></li>
</ul>
</body></html>
"""


def test_label_only_consolidated_page_needs_standalone_layer():
    parsed = ScreenerClient()._parse_page("PAGEIND", LABEL_ONLY_HTML)
    assert needs_standalone_layer(parsed) is True


def test_page_with_year_columns_keeps_existing_parse():
    parsed = ScreenerClient()._parse_page("GROWW", FULL_HTML)
    assert needs_standalone_layer(parsed) is False
    chosen = apply_standalone_layer(parsed, {"pnl": []})
    assert chosen is parsed


def test_standalone_layer_replaces_label_only_tables():
    client = ScreenerClient()
    consolidated = client._parse_page("PAGEIND", LABEL_ONLY_HTML)
    standalone = client._parse_page("PAGEIND", FULL_HTML)
    chosen = apply_standalone_layer(consolidated, standalone)
    sales = chosen["pnl"][0]
    assert sales["Mar 2026"] == 5247
    assert chosen["ratios"]["stock_p/e"] == 52.3
    assert chosen["ratios"]["roe"] == 54.3
