"""Extended Screener ratios from the public company page."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.integrations.screener_ratio_layer import extract_extended_ratios

PAGE_HTML = """
<html><body>
<ul id="top-ratios">
  <li>
    <span class="name">Market Cap</span>
    <span class="nowrap value">₹ <span class="number">15,80,194</span> Cr.</span>
  </li>
  <li>
    <span class="name">Current Price</span>
    <span class="nowrap value">₹ <span class="number">1,168</span></span>
  </li>
  <li>
    <span class="name">High / Low</span>
    <span class="nowrap value">₹ <span class="number">1,612</span> / <span class="number">1,161</span></span>
  </li>
  <li>
    <span class="name">Stock P/E</span>
    <span class="nowrap value"><span class="number">21.2</span></span>
  </li>
  <li>
    <span class="name">Book Value</span>
    <span class="nowrap value">₹ <span class="number">668</span></span>
  </li>
  <li>
    <span class="name">Dividend Yield</span>
    <span class="nowrap value"><span class="number">0.51</span> %</span>
  </li>
  <li>
    <span class="name">ROCE</span>
    <span class="nowrap value"><span class="number">10.3</span> %</span>
  </li>
  <li>
    <span class="name">ROE</span>
    <span class="nowrap value"><span class="number">8.91</span> %</span>
  </li>
  <li>
    <span class="name">Face Value</span>
    <span class="nowrap value">₹ <span class="number">10.0</span></span>
  </li>
</ul>
<table class="ranges-table">
  <tr><th colspan="2">Compounded Sales Growth</th></tr>
  <tr><td>10 Years:</td><td>15%</td></tr>
  <tr><td>5 Years:</td><td>18%</td></tr>
  <tr><td>3 Years:</td><td>6%</td></tr>
  <tr><td>TTM:</td><td>15%</td></tr>
</table>
<table class="ranges-table">
  <tr><th colspan="2">Compounded Profit Growth</th></tr>
  <tr><td>3 Years:</td><td>5%</td></tr>
  <tr><td>TTM:</td><td>0%</td></tr>
</table>
<table class="ranges-table">
  <tr><th colspan="2">Return on Equity</th></tr>
  <tr><td>3 Years:</td><td>9%</td></tr>
  <tr><td>Last Year:</td><td>9%</td></tr>
</table>
<section id="shareholding">
  <h2>Shareholding Pattern</h2>
  <div>
    <table>
      <tr><th></th><th>Dec 2025</th><th>Mar 2026</th><th>Jun 2026</th></tr>
      <tr><td>Promoters+</td><td>50.02%</td><td>50.10%</td><td>50.50%</td></tr>
      <tr><td>FIIs+</td><td>18.10%</td><td>19.40%</td><td>20.10%</td></tr>
      <tr><td>DIIs+</td><td>17.00%</td><td>16.50%</td><td>16.20%</td></tr>
    </table>
  </div>
  <div id="yearly-shp" class="hidden">
    <table>
      <tr><th></th><th>Mar 2023</th><th>Mar 2024</th><th>Mar 2025</th><th>Mar 2026</th></tr>
      <tr><td>Promoters+</td><td>51.00%</td><td>50.80%</td><td>50.40%</td><td>50.10%</td></tr>
      <tr><td>FIIs+</td><td>22.00%</td><td>21.00%</td><td>20.00%</td><td>19.40%</td></tr>
      <tr><td>DIIs+</td><td>14.00%</td><td>15.00%</td><td>16.00%</td><td>16.50%</td></tr>
    </table>
  </div>
</section>
</body></html>
"""


def test_extended_ratios_include_price_growth_and_holding_changes():
    soup = BeautifulSoup(PAGE_HTML, "lxml")
    ratios = extract_extended_ratios(soup)

    assert ratios["market_cap"] == 1580194
    assert ratios["current_price"] == 1168
    assert ratios["high_price"] == 1612
    assert ratios["low_price"] == 1161
    assert ratios["book_value"] == 668
    assert ratios["dividend_yield"] == 0.51
    assert ratios["sales_growth_3y"] == 6
    assert ratios["sales_growth_ttm"] == 15
    assert ratios["profit_growth_3y"] == 5
    assert ratios["fii_holding"] == 20.10
    assert ratios["dii_holding"] == 16.20
    assert ratios["fii_holding_change"] == 0.70
    assert ratios["dii_holding_change"] == -0.30
    assert ratios["fii_holding_change_3y"] == -2.60
    assert ratios["dii_holding_change_3y"] == 2.50
    assert ratios["promoter_holding_change"] == 0.40
