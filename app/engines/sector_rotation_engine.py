"""Sector relative strength and momentum within scan universe."""

from collections import defaultdict
from typing import Any

import pandas as pd

from app.core.models.scan import SectorRotationEntry


class SectorRotationEngine:
    def rank_sectors(
        self,
        stock_meta: dict[str, dict],
        technicals: dict[str, dict],
        fundamentals: dict[str, dict],
    ) -> list[SectorRotationEntry]:
        """Rank sectors by avg 6M return and fundamental quality."""
        sector_rets: dict[str, list[float]] = defaultdict(list)
        sector_roe: dict[str, list[float]] = defaultdict(list)
        sector_counts: dict[str, int] = defaultdict(int)

        for sym, meta in stock_meta.items():
            sector = meta.get("sector", "Unknown")
            tech = technicals.get(sym, {})
            fund = fundamentals.get(sym, {})
            sector_counts[sector] += 1
            if tech.get("ret_6m") is not None:
                sector_rets[sector].append(tech["ret_6m"])
            if fund.get("roe") is not None:
                sector_roe[sector].append(fund["roe"])

        rows = []
        for sector in sector_counts:
            rets = sector_rets.get(sector, [])
            roes = sector_roe.get(sector, [])
            avg_ret = sum(rets) / len(rets) if rets else 0
            avg_roe = sum(roes) / len(roes) if roes else 0
            momentum = min(100, max(0, 50 + avg_ret))
            quality = min(100, max(0, avg_roe * 3))
            rs_score = round(momentum * 0.7 + quality * 0.3, 2)
            rows.append(
                {
                    "sector": sector,
                    "relative_strength": rs_score,
                    "avg_return_6m": round(avg_ret, 2),
                    "avg_roe": round(avg_roe, 2),
                    "stock_count": sector_counts[sector],
                }
            )

        if not rows:
            return []

        df = pd.DataFrame(rows).sort_values("relative_strength", ascending=False)
        top_rs = df["relative_strength"].max()
        entries = []
        for _, row in df.iterrows():
            rs = row["relative_strength"]
            if rs >= top_rs * 0.9:
                tier = "strongest"
            elif rs >= top_rs * 0.6:
                tier = "neutral"
            else:
                tier = "weakest"
            entries.append(
                SectorRotationEntry(
                    sector=row["sector"],
                    relative_strength=rs,
                    momentum_score=round(row["relative_strength"], 2),
                    tier=tier,
                    stock_count=int(row["stock_count"]),
                    avg_return_6m=row["avg_return_6m"],
                )
            )
        return entries

    def sector_weights_for_scoring(
        self, rotation: list[SectorRotationEntry]
    ) -> dict[str, float]:
        """Multiplier 0.9-1.1 by sector tier."""
        weights = {}
        for e in rotation:
            if e.tier == "strongest":
                weights[e.sector] = 1.1
            elif e.tier == "weakest":
                weights[e.sector] = 0.9
            else:
                weights[e.sector] = 1.0
        return weights
