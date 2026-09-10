"""Portfolio construction: equal weight, risk parity, sector balanced."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class PortfolioAllocation:
    symbol: str
    weight: float
    sector: str


class PortfolioOptimizer:
    def equal_weight(self, symbols: list[str], sectors: dict[str, str]) -> list[PortfolioAllocation]:
        w = 1.0 / len(symbols) if symbols else 0
        return [
            PortfolioAllocation(symbol=s, weight=round(w, 4), sector=sectors.get(s, "Unknown"))
            for s in symbols
        ]

    def risk_parity(self, symbols: list[str], volatilities: dict[str, float], sectors: dict[str, str]) -> list[PortfolioAllocation]:
        inv_vol = {s: 1.0 / max(volatilities.get(s, 0.2), 0.01) for s in symbols}
        total = sum(inv_vol.values())
        return [
            PortfolioAllocation(
                symbol=s,
                weight=round(inv_vol[s] / total, 4),
                sector=sectors.get(s, "Unknown"),
            )
            for s in symbols
        ]

    def sector_balanced(
        self,
        symbols: list[str],
        sectors: dict[str, str],
        max_sector_weight: float = 0.30,
    ) -> list[PortfolioAllocation]:
        """Cap sector exposure while equal-weighting within sector."""
        from collections import defaultdict

        by_sector: dict[str, list[str]] = defaultdict(list)
        for s in symbols:
            by_sector[sectors.get(s, "Unknown")].append(s)

        n_sectors = len(by_sector)
        sector_weight = min(1.0 / n_sectors, max_sector_weight)
        allocations = []
        for sector, syms in by_sector.items():
            w_each = sector_weight / len(syms)
            for s in syms:
                allocations.append(PortfolioAllocation(symbol=s, weight=round(w_each, 4), sector=sector))
        # Normalize
        total = sum(a.weight for a in allocations)
        for a in allocations:
            a.weight = round(a.weight / total, 4)
        return allocations

    def optimize_from_scores(
        self,
        scores_df: pd.DataFrame,
        sectors: dict[str, str],
        method: str = "equal_weight",
        top_n: int = 15,
    ) -> list[PortfolioAllocation]:
        top = scores_df.head(top_n)["symbol"].tolist()
        if method == "risk_parity":
            vols = {row["symbol"]: row.get("atr_pct", 3) for _, row in scores_df.iterrows()}
            return self.risk_parity(top, vols, sectors)
        if method == "sector_balanced":
            return self.sector_balanced(top, sectors)
        return self.equal_weight(top, sectors)
