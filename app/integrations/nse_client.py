"""NSE supplementary data: FII/DII flows, ban list stubs."""

import logging
from typing import Any

import httpx
import pandas as pd

logger = logging.getLogger(__name__)

NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}


class NSEClient:
    BASE = "https://www.nseindia.com"

    async def get_fii_dii_flow(self) -> dict[str, float]:
        """Fetch recent FII/DII net flows (aggregate market-level)."""
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                await client.get(self.BASE, headers=NSE_HEADERS)
                resp = await client.get(
                    f"{self.BASE}/api/fiidiiTradeReact",
                    headers={**NSE_HEADERS, "Referer": f"{self.BASE}/"},
                )
            if resp.status_code != 200:
                return {"fii_net_30d": 0.0, "dii_net_30d": 0.0}

            data = resp.json()
            fii_total = 0.0
            dii_total = 0.0
            for row in data if isinstance(data, list) else []:
                cat = str(row.get("category", "")).upper()
                val = float(row.get("netValue", 0) or 0)
                if "FII" in cat or "FPI" in cat:
                    fii_total += val
                elif "DII" in cat:
                    dii_total += val
            return {"fii_net_30d": fii_total, "dii_net_30d": dii_total}
        except Exception as e:
            logger.warning("NSE FII/DII fetch failed: %s", e)
            return {"fii_net_30d": 0.0, "dii_net_30d": 0.0}

    async def get_ban_list(self) -> set[str]:
        """Securities under ASM/gsm ban — stub returns empty; extend with NSE API."""
        return set()

    async def get_delivery_pct(self, symbol: str) -> float | None:
        """Delivery % from bhavcopy — placeholder."""
        return None
