"""Hard filters — pre-score elimination."""

import logging
from typing import Any

from app.config import settings
from app.engines.data_fetcher import SymbolData

logger = logging.getLogger(__name__)

BFSI_SECTORS = {"Financial Services", "Banks", "NBFC", "Insurance"}
NBFC_KEYWORDS = {"NBFC", "Finance", "Capital"}


class FilterEngine:
    def apply(
        self,
        symbol_data: list[SymbolData],
        technicals: dict[str, dict[str, float]],
        fundamentals: dict[str, dict[str, float]],
        strategies: list[str],
        ban_list: set[str],
    ) -> tuple[list[SymbolData], list[dict]]:
        passed: list[SymbolData] = []
        excluded: list[dict] = []
        allow_negative_pat = "contrarian" in strategies

        for sd in symbol_data:
            sym = sd.meta.symbol
            tech = technicals.get(sym, {})
            fund = fundamentals.get(sym, {})
            reasons: list[str] = []

            if sym in ban_list:
                reasons.append("regulatory_ban")

            if not sd.complete:
                reasons.append("data_incomplete")

            pledging = fund.get("promoter_pledging", 0) or 0
            if pledging > 60:
                reasons.append("high_pledging")

            de = fund.get("debt_to_equity", 0) or 0
            sector = sd.meta.sector
            is_nbfc = any(k in sector for k in NBFC_KEYWORDS)
            is_bfsi = sector in BFSI_SECTORS or is_nbfc
            de_limit = 8.0 if is_nbfc else (8.0 if is_bfsi else 3.0)
            if de > de_limit:
                reasons.append("high_debt")

            neg_ocf = fund.get("ocf_negative_years", 0) or 0
            if neg_ocf >= 3:
                reasons.append("negative_ocf_3y")

            pat = fund.get("pat_latest", fund.get("pat_cagr_3y", 0))
            if not allow_negative_pat and fund.get("pat_cagr_3y") is not None:
                if fund.get("pat_cagr_3y", 0) < -50:
                    reasons.append("negative_pat")

            avg_val = tech.get("avg_daily_value", 0) or 0
            if avg_val < settings.min_daily_value_inr:
                reasons.append("low_liquidity")

            if len(sd.price_df) < 252 * settings.min_listing_years * 0.6:
                reasons.append("insufficient_history")

            change_pct = abs(sd.quote.get("change_pct", 0) or 0)
            if change_pct >= 19.5:
                reasons.append("circuit_hit")

            if reasons:
                excluded.append({"symbol": sym, "reasons": reasons})
            else:
                passed.append(sd)

        return passed, excluded
