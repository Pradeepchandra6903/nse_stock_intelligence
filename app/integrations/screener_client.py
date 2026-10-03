"""Rate-limited Screener.in fundamental data scraper with section-targeted parsing."""

import asyncio
import logging
import re
from io import StringIO
from typing import Any

import httpx
import pandas as pd
from bs4 import BeautifulSoup, Tag

from app.config import settings
from app.integrations.screener_ratio_layer import extract_extended_ratios
from app.integrations.screener_result_layer import apply_standalone_layer, needs_standalone_layer

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
]

SYMBOL_SLUG_MAP: dict[str, str] = {
    "L&TFH": "LTFH",
    "HEG": "HEGAM",
}

_SECTION_HEADINGS = {
    "pnl": ["Profit & Loss", "Profit and Loss"],
    "balance_sheet": ["Balance Sheet"],
    "cash_flow": ["Cash Flow Statement", "Cash Flow"],
    "quarterly": ["Quarterly Results"],
}

_failed_cache: dict[str, float] = {}
_FAIL_CACHE_TTL = 3600

_PE_CHART_QUERY = "Price+to+Earning-Median+PE-EPS"


def pe_series_from_chart(payload: dict[str, Any]) -> list[float]:
    """Extract the 'Price to Earning' value series from Screener's chart API payload."""
    for dataset in payload.get("datasets", []):
        if dataset.get("metric") == "Price to Earning":
            out: list[float] = []
            for point in dataset.get("values", []):
                try:
                    out.append(float(point[1]))
                except (TypeError, ValueError, IndexError):
                    continue
            return out
    return []


class ScreenerClient:
    def __init__(self) -> None:
        self._semaphore = asyncio.Semaphore(1)
        self._ua_idx = 0
        self._client: httpx.AsyncClient | None = None

    def _next_ua(self) -> str:
        ua = USER_AGENTS[self._ua_idx % len(USER_AGENTS)]
        self._ua_idx += 1
        return ua

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Referer": "https://www.screener.in/",
                },
            )
        return self._client

    def _screener_slug(self, symbol: str) -> str:
        return SYMBOL_SLUG_MAP.get(symbol, symbol)

    async def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        """Scrape consolidated company page; return normalized dict."""
        import time

        cache_key = symbol
        if cache_key in _failed_cache:
            if time.time() - _failed_cache[cache_key] < _FAIL_CACHE_TTL:
                return {}
            del _failed_cache[cache_key]

        async with self._semaphore:
            await asyncio.sleep(settings.screener_delay_seconds)
            slug = self._screener_slug(symbol)
            url = f"https://www.screener.in/company/{slug}/consolidated/"
            headers = {"User-Agent": self._next_ua()}

            for attempt in range(3):
                try:
                    client = await self._get_client()
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 429:
                        await asyncio.sleep(2 ** attempt * 2)
                        continue
                    on_standalone = False
                    if resp.status_code == 404:
                        on_standalone = True
                        url_standalone = f"https://www.screener.in/company/{slug}/"
                        resp = await client.get(url_standalone, headers=headers)
                    if resp.status_code != 200:
                        logger.warning("Screener %s status %s", symbol, resp.status_code)
                        _failed_cache[cache_key] = time.time()
                        return {}

                    parsed = self._parse_page(symbol, resp.text)
                    if needs_standalone_layer(parsed) and not on_standalone:
                        standalone_url = f"https://www.screener.in/company/{slug}/"
                        standalone_resp = await client.get(standalone_url, headers=headers)
                        if standalone_resp.status_code == 200:
                            repaired = self._parse_page(symbol, standalone_resp.text)
                            parsed = apply_standalone_layer(parsed, repaired)
                    return parsed
                except Exception as e:
                    logger.warning("Screener fetch %s attempt %s: %s", symbol, attempt, e)
                    await asyncio.sleep(2 ** attempt)

            _failed_cache[cache_key] = time.time()
            return {}

    def _parse_page(self, symbol: str, html: str) -> dict[str, Any]:
        soup = BeautifulSoup(html, "lxml")
        result: dict[str, Any] = {
            "symbol": symbol,
            "name": self._extract_name(soup),
            "sector": self._extract_sector(soup),
            "ratios": self._merge_extended_ratios(soup),
            "shareholding": self._extract_shareholding(soup),
            "shareholding_history": self._extract_shareholding_history(soup),
            "company_id": self._extract_company_id(soup),
        }

        for key, headings in _SECTION_HEADINGS.items():
            try:
                df = self._find_section_table(soup, headings)
                if df is not None and not df.empty:
                    result[key] = self._table_to_records(df)
                else:
                    result[key] = []
            except Exception as e:
                logger.debug("Section '%s' parse for %s: %s", key, symbol, e)
                result[key] = []

        return result

    def _find_section_table(self, soup: BeautifulSoup, heading_texts: list[str]) -> pd.DataFrame | None:
        """Find a table by its parent section heading rather than by index."""
        for text in heading_texts:
            for section in soup.find_all("section"):
                header = section.find(re.compile(r"h[1-6]"))
                if not header:
                    continue
                if text.lower() in header.get_text(strip=True).lower():
                    table = section.find("table")
                    if table and isinstance(table, Tag):
                        dfs = pd.read_html(StringIO(str(table)))
                        if dfs:
                            return dfs[0]

            heading = soup.find(string=re.compile(re.escape(text), re.I))
            if not heading:
                continue
            parent = heading.find_parent("section") or heading.find_parent("div")
            if not parent:
                continue
            table = parent.find("table")
            if table and isinstance(table, Tag):
                dfs = pd.read_html(StringIO(str(table)))
                if dfs:
                    return dfs[0]

        return None

    def _extract_name(self, soup: BeautifulSoup) -> str:
        h1 = soup.find("h1")
        return h1.get_text(strip=True) if h1 else ""

    def _extract_sector(self, soup: BeautifulSoup) -> str:
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/sector/" in href:
                return a.get_text(strip=True)
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/market/" in href:
                return a.get_text(strip=True)
        return "Unknown"

    def _merge_extended_ratios(self, soup: BeautifulSoup) -> dict[str, float | None]:
        """Keep the existing ratio parse, and fill gaps from the public page."""
        ratios = self._extract_top_ratios(soup)
        extended = extract_extended_ratios(soup)
        for key, value in extended.items():
            if ratios.get(key) is None:
                ratios[key] = value
        return ratios

    def _extract_top_ratios(self, soup: BeautifulSoup) -> dict[str, float | None]:
        ratios: dict[str, float | None] = {}
        ul = soup.find("ul", id="top-ratios")
        if not ul:
            return ratios
        for li in ul.find_all("li"):
            name_el = li.find("span", class_="name")
            val_el = li.find("span", class_="value")
            if name_el and val_el:
                key = name_el.get_text(strip=True).lower().replace(" ", "_")
                ratios[key] = self._parse_number(val_el.get_text(strip=True))
        return ratios

    def _extract_shareholding(self, soup: BeautifulSoup) -> dict[str, float | None]:
        sh: dict[str, float | None] = {}
        section = soup.find(string=re.compile("Shareholding Pattern", re.I))
        if not section:
            return sh
        parent = section.find_parent("section") or section.find_parent("div")
        if not parent:
            return sh
        for row in parent.find_all("tr"):
            cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
            if len(cells) >= 2 and "%" in cells[-1]:
                key = cells[0].lower().replace(" ", "_")
                sh[key] = self._parse_number(cells[-1])
        return sh

    def _extract_shareholding_history(self, soup: BeautifulSoup) -> list[dict[str, str]]:
        """All quarter columns of the shareholding table.

        Row format matches other cached tables: label under 'Unnamed: 0',
        quarter columns as 'Mon YYYY' with bare numeric strings.
        """
        marker = soup.find(string=re.compile("Shareholding Pattern", re.I))
        if not marker:
            return []
        parent = marker.find_parent("section") or marker.find_parent("div")
        table = parent.find("table") if parent else None
        if not table or not isinstance(table, Tag):
            return []

        rows = table.find_all("tr")
        if len(rows) < 2:
            return []
        header = [c.get_text(strip=True) for c in rows[0].find_all(["th", "td"])]

        out: list[dict[str, str]] = []
        for tr in rows[1:]:
            cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
            if len(cells) != len(header) or not cells[0]:
                continue
            record = {"Unnamed: 0": cells[0]}
            for col_name, value in zip(header[1:], cells[1:]):
                if col_name:
                    record[col_name] = value.replace("%", "").strip()
            out.append(record)
        return out

    def _extract_company_id(self, soup: BeautifulSoup) -> int | None:
        el = soup.find(attrs={"data-company-id": True})
        if el is None:
            return None
        try:
            return int(el["data-company-id"])
        except (ValueError, TypeError):
            return None

    async def fetch_pe_history(self, company_id: int, days: int = 1825) -> list[float]:
        """Daily PE series from Screener's chart API (default ~5 years)."""
        async with self._semaphore:
            await asyncio.sleep(settings.screener_delay_seconds)
            url = (
                f"https://www.screener.in/api/company/{company_id}/chart/"
                f"?q={_PE_CHART_QUERY}&days={days}"
            )
            try:
                client = await self._get_client()
                resp = await client.get(url, headers={"User-Agent": self._next_ua()})
                if resp.status_code != 200:
                    logger.warning("Screener PE chart %s status %s", company_id, resp.status_code)
                    return []
                return pe_series_from_chart(resp.json())
            except Exception as e:
                logger.warning("Screener PE chart %s failed: %s", company_id, e)
                return []

    @staticmethod
    def _parse_number(text: str) -> float | None:
        if not text or text in ("-", "N/A", ""):
            return None
        text = text.replace(",", "").replace("%", "").strip()
        mult = 1.0
        if text.endswith("Cr"):
            text = text[:-2].strip()
        elif text.endswith("L"):
            text = text[:-1].strip()
            mult = 0.01
        try:
            return float(text) * mult
        except ValueError:
            return None

    @staticmethod
    def _table_to_records(df: pd.DataFrame) -> list[dict]:
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]
        return df.to_dict(orient="records")
