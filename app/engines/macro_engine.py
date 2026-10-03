"""Macro regime: risk-on/risk-off from market proxies."""

import logging
from datetime import datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class MacroEngine:
    """Fetch macro proxies and compute risk-on score (0-100)."""

    async def fetch_snapshot(
        self,
        india_vix_change_pct: float | None = None,
        india_vix: float | None = None,
        participant_oi: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        snapshot: dict[str, Any] = {
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "usdinr": None,
            "crude_usd": None,
            "india_vix_proxy": india_vix_change_pct,
            "india_vix": india_vix,
            "participant_oi": participant_oi or {},
            "risk_on_score": 50.0,
            "regime_label": "neutral",
            "sources": [],
        }
        if india_vix_change_pct is not None:
            snapshot["sources"].append("nse:india_vix")

        # Yahoo finance chart API (no key) — best-effort. NSE VIX wins when supplied.
        symbols = {"usdinr": "INR=X", "crude_usd": "CL=F"}
        if india_vix_change_pct is None:
            symbols["india_vix_proxy"] = "^INDIAVIX"
        async with httpx.AsyncClient(timeout=15.0) as client:
            for key, ysym in symbols.items():
                chg = await self._yahoo_change(client, ysym)
                if chg is not None:
                    snapshot[key] = chg
                    snapshot["sources"].append(ysym)

        score = 50.0
        usd = snapshot.get("usdinr")
        crude = snapshot.get("crude_usd")
        vix = snapshot.get("india_vix_proxy")
        if usd is not None:
            score -= usd * 2  # INR weakening = risk-off
        if crude is not None:
            score -= crude * 1.5
        if vix is not None:
            score -= vix * 3

        snapshot["risk_on_score"] = round(max(0, min(100, score)), 2)
        if snapshot["risk_on_score"] >= 60:
            snapshot["regime_label"] = "risk_on"
        elif snapshot["risk_on_score"] <= 40:
            snapshot["regime_label"] = "risk_off"
        else:
            snapshot["regime_label"] = "neutral"

        return snapshot

    async def _yahoo_change(self, client: httpx.AsyncClient, symbol: str) -> float | None:
        try:
            url = (
                f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
                "?range=1mo&interval=1d"
            )
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                return None
            data = resp.json()
            closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
            closes = [c for c in closes if c is not None]
            if len(closes) < 2:
                return None
            return round((closes[-1] - closes[0]) / closes[0] * 100, 2)
        except Exception as e:
            logger.debug("Macro fetch %s: %s", symbol, e)
            return None
