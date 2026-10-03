"""Read the extra public Screener ratios that the default parser drops.

Market cap, price, book value, and dividend yield sit in span.number beside a
rupee sign, so the older text parser returns null. Growth and ROE ranges, and
FII/DII/promoter changes, are on the same page.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

_PERIOD = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+20\d{2}",
    re.IGNORECASE,
)
_RANGE_PREFIX = {
    "compounded sales growth": "sales_growth",
    "compounded profit growth": "profit_growth",
    "stock price cagr": "price_cagr",
    "return on equity": "roe",
}
_RANGE_PERIOD = {
    "10 years": "10y",
    "5 years": "5y",
    "3 years": "3y",
    "1 year": "1y",
    "ttm": "ttm",
    "last year": "last_year",
}


def extract_extended_ratios(soup: BeautifulSoup) -> dict[str, float]:
    """Ratios from the public company page, keyed for the fundamentals payload."""
    out: dict[str, float] = {}
    out.update(_top_ratio_numbers(soup))
    out.update(_range_tables(soup))
    out.update(_holding_changes(soup))
    return out


def _num(text: str) -> float | None:
    cleaned = text.replace(",", "").replace("%", "").replace("₹", "").strip()
    if not cleaned or cleaned in {"-", "N/A"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _top_ratio_numbers(soup: BeautifulSoup) -> dict[str, float]:
    ul = soup.find("ul", id="top-ratios")
    if not ul:
        return {}
    out: dict[str, float] = {}
    for li in ul.find_all("li"):
        name_el = li.find("span", class_="name")
        if name_el is None:
            continue
        numbers = [_num(node.get_text(strip=True)) for node in li.select("span.number")]
        numbers = [value for value in numbers if value is not None]
        if not numbers:
            continue
        label = name_el.get_text(" ", strip=True)
        if label.lower().startswith("high") and len(numbers) >= 2:
            out["high_price"] = numbers[0]
            out["low_price"] = numbers[1]
        key = label.lower().replace(" ", "_")
        out[key] = numbers[0]
    return out


def _range_tables(soup: BeautifulSoup) -> dict[str, float]:
    out: dict[str, float] = {}
    for table in soup.select("table.ranges-table"):
        title_el = table.find("th")
        if title_el is None:
            continue
        prefix = _RANGE_PREFIX.get(title_el.get_text(" ", strip=True).lower())
        if prefix is None:
            continue
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
            if len(cells) < 2:
                continue
            period = _RANGE_PERIOD.get(cells[0].rstrip(":").lower())
            value = _num(cells[1])
            if period and value is not None:
                out[f"{prefix}_{period}"] = value
    return out


def _holding_changes(soup: BeautifulSoup) -> dict[str, float]:
    marker = soup.find(string=re.compile("Shareholding Pattern", re.I))
    if marker is None:
        return {}
    parent = marker.find_parent("section") or marker.find_parent("div")
    if parent is None:
        return {}
    quarterly: dict[str, list[tuple[str, float]]] = {}
    annual: dict[str, list[tuple[str, float]]] = {}
    for table in parent.find_all("table"):
        is_annual, series = _table_series(table)
        target = annual if is_annual else quarterly
        target.update(series)
    return _holding_fields(quarterly, annual)


def _table_series(table: Tag) -> tuple[bool, dict[str, list[tuple[str, float]]]]:
    rows = table.find_all("tr")
    if len(rows) < 2:
        return False, {}
    header = [c.get_text(strip=True) for c in rows[0].find_all(["th", "td"])]
    period_idx = [i for i, cell in enumerate(header) if _PERIOD.search(cell)]
    march_count = sum(1 for i in period_idx if header[i].lower().startswith("mar"))
    is_annual = march_count >= 4 and march_count >= len(period_idx) - 1
    series: dict[str, list[tuple[str, float]]] = {}
    for tr in rows[1:]:
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        if not cells or not cells[0]:
            continue
        points: list[tuple[str, float]] = []
        for i in period_idx:
            if i >= len(cells):
                continue
            value = _num(cells[i])
            if value is not None:
                points.append((header[i], value))
        if points:
            series[cells[0]] = points
    return is_annual, series


def _holding_fields(
    quarterly: dict[str, list[tuple[str, float]]],
    annual: dict[str, list[tuple[str, float]]],
) -> dict[str, float]:
    out: dict[str, float] = {}
    names = (("fii", "fii_holding"), ("dii", "dii_holding"), ("promoter", "promoter_holding"))
    for prefix, key in names:
        points = _row(quarterly, prefix)
        if points:
            out[key] = points[-1][1]
        if len(points) >= 2:
            out[f"{key}_change"] = round(points[-1][1] - points[-2][1], 2)
        change_3y = _three_year_change(_row(annual, prefix))
        if change_3y is not None:
            out[f"{key}_change_3y"] = change_3y
    return out


def _row(series: dict[str, list[tuple[str, float]]], prefix: str) -> list[tuple[str, float]]:
    for label, points in series.items():
        if label.lower().startswith(prefix):
            return points
    return []


def _three_year_change(points: list[tuple[str, float]]) -> float | None:
    if len(points) < 2:
        return None
    latest_label, latest = points[-1]
    target = _shift_year(latest_label, -3)
    for label, value in points:
        if label.lower() == target:
            return round(latest - value, 2)
    marches = [(label, value) for label, value in points if label.lower().startswith("mar")]
    if len(marches) <= 3:
        return None
    return round(marches[-1][1] - marches[-4][1], 2)


def _shift_year(label: str, years: int) -> str:
    match = _PERIOD.search(label)
    if match is None:
        return ""
    month = match.group(1)
    year = int(match.group(0).split()[-1])
    return f"{month} {year + years}".lower()
