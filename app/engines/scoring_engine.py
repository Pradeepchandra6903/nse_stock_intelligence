"""Multi-factor scoring with percentile normalization within universe."""

import logging
from typing import Any

import numpy as np
import pandas as pd

from app.engines.strategy_weights import blend_strategy_weights
from app.utils import percentile_score

logger = logging.getLogger(__name__)

FUND_FACTORS = [
    # (key, lower_is_better_or_curve, weight)
    ("revenue_cagr_3y", False, 0.07),
    ("pat_cagr_3y", False, 0.07),
    ("roe", False, 0.09),
    ("roce", False, 0.06),
    ("fcf_yield", False, 0.05),
    ("pe", True, 0.07),
    ("pb", True, 0.05),
    ("debt_to_equity", True, 0.06),
    ("pat_volatility", True, 0.04),
    ("promoter_holding", False, 0.05),
    ("promoter_pledging", True, 0.06),
    ("earnings_quality", False, 0.05),
    ("ebitda_margin", False, 0.05),
    ("net_margin", False, 0.04),
    ("interest_coverage", False, 0.04),
    ("fcf_to_pat", False, 0.05),
    ("dividend_yield", False, 0.04),
    ("peg", True, 0.03),
    ("ev_ebitda", True, 0.03),
]

TECH_FACTORS = [
    ("ret_6m", False, 0.15),
    ("ret_1m", False, 0.10),
    ("proximity_52w_high", False, 0.12),
    ("rsi_14", "rsi_curve", 0.10),
    ("macd_bullish", False, 0.08),
    ("above_ema_200", False, 0.12),
    ("volume_trend", False, 0.10),
    ("atr_pct", "atr_curve", 0.08),
    ("breakout", False, 0.15),
]

SENT_FACTORS = [
    ("fii_net_30d", False, 0.20),
    ("dii_net_30d", False, 0.15),
    ("news_sentiment", False, 0.15),
    ("analyst_score", False, 0.20),
    ("beta", "beta_curve", 0.10),
    ("insider_buying", False, 0.10),
    ("oi_change", False, 0.10),
]

STRATEGY_CURVE_ALIAS: dict[str, str] = {
    "intraday_momentum": "swing",
    "positional_trading": "swing",
    "long_term_compounders": "quality",
    "low_volatility": "quality",
    "alpha_discovery": "momentum",
    "multibagger": "growth",
    "sector_rotation": "event",
    "ai_quant_hybrid": "momentum",
}


class ScoringEngine:
    def score_universe(
        self,
        symbols: list[str],
        fundamentals: dict[str, dict[str, float]],
        technicals: dict[str, dict[str, float]],
        sentiments: dict[str, dict[str, float]],
        strategies: list[str],
        strategy_blend: dict[str, float] | None = None,
        primary_strategy: str | None = None,
    ) -> pd.DataFrame:
        primary = primary_strategy or (strategies[0] if strategies else "momentum")
        weights = blend_strategy_weights(strategies, strategy_blend)

        fund_scores = self._score_group(symbols, fundamentals, FUND_FACTORS, primary)
        tech_scores = self._score_group(symbols, technicals, TECH_FACTORS, primary)
        sent_scores = self._score_group(symbols, sentiments, SENT_FACTORS, primary)

        fund_details = fund_scores.pop("_details", {})
        tech_details = tech_scores.pop("_details", {})
        sent_details = sent_scores.pop("_details", {})

        rows = []
        for sym in symbols:
            f = fund_scores.get(sym, 50.0)
            t = tech_scores.get(sym, 50.0)
            s = sent_scores.get(sym, 50.0)
            composite = weights["fund"] * f + weights["tech"] * t + weights["sent"] * s
            breakdown = {}
            for prefix, det in [("fund", fund_details), ("tech", tech_details), ("sent", sent_details)]:
                for k, v in det.get(sym, {}).items():
                    breakdown[f"{prefix}_{k}"] = v
            rows.append(
                {
                    "symbol": sym,
                    "fund_score": round(f, 2),
                    "tech_score": round(t, 2),
                    "sent_score": round(s, 2),
                    "composite_score": round(composite, 2),
                    "factor_breakdown": breakdown,
                }
            )

        df = pd.DataFrame(rows)
        if not df.empty:
            df = df.sort_values("composite_score", ascending=False).reset_index(drop=True)
            df["rank"] = df.index + 1
        return df

    def _score_group(
        self,
        symbols: list[str],
        data: dict[str, dict[str, float]],
        factors: list[tuple],
        strategy: str,
    ) -> dict[str, Any]:
        curve_strategy = STRATEGY_CURVE_ALIAS.get(strategy, strategy)

        composite: dict[str, float] = {sym: 0.0 for sym in symbols}
        details: dict[str, dict[str, float]] = {sym: {} for sym in symbols}

        for factor_def in factors:
            key = factor_def[0]
            inverse_or_curve = factor_def[1]
            weight = factor_def[2]

            values = pd.Series({s: data.get(s, {}).get(key, np.nan) for s in symbols})

            for sym in symbols:
                val = values.get(sym, np.nan)
                if pd.isna(val):
                    sub = 50.0
                elif inverse_or_curve == "rsi_curve":
                    sub = self._rsi_sweet_spot(val, curve_strategy)
                elif inverse_or_curve == "atr_curve":
                    sub = self._atr_curve(val, curve_strategy)
                elif inverse_or_curve == "beta_curve":
                    sub = self._beta_curve(val, curve_strategy)
                elif inverse_or_curve is True:
                    sub = percentile_score(values, val, inverse=True)
                else:
                    sub = percentile_score(values, val, inverse=False)

                if np.isnan(sub):
                    sub = 50.0
                details[sym][key] = sub
                composite[sym] += weight * sub

        composite["_details"] = details  # type: ignore[assignment]
        return composite

    @staticmethod
    def _rsi_sweet_spot(rsi: float, strategy: str) -> float:
        if strategy == "swing":
            if 40 <= rsi <= 65:
                return 100 - abs(rsi - 52.5) * 2
            return max(0, 50 - abs(rsi - 52.5))
        if strategy in ("value", "contrarian"):
            return 100 - rsi if rsi > 50 else rsi * 1.2
        return 100 - abs(rsi - 55) * 1.5

    @staticmethod
    def _atr_curve(atr_pct: float, strategy: str) -> float:
        if strategy == "swing":
            return 100 if 2 <= atr_pct <= 6 else max(0, 60 - abs(atr_pct - 4) * 10)
        return 100 - abs(atr_pct - 3) * 8

    @staticmethod
    def _beta_curve(beta: float, strategy: str) -> float:
        if strategy in ("momentum", "growth"):
            return min(100, beta * 40)
        if strategy in ("dividend", "quality"):
            return 100 - abs(beta - 0.8) * 30
        return 50.0
