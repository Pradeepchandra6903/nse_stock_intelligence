"""Sentiment and flow scoring inputs."""

import logging
from typing import Any

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

logger = logging.getLogger(__name__)

_analyzer = SentimentIntensityAnalyzer()


class SentimentEngine:
    def compute(
        self,
        market_flows: dict[str, float],
        fundamentals: dict[str, Any],
        technical: dict[str, float],
        news_text: str | None = None,
        oi_change: float | None = None,
    ) -> dict[str, float]:
        out: dict[str, float] = {
            "fii_net_30d": market_flows.get("fii_net_30d", 0.0),
            "dii_net_30d": market_flows.get("dii_net_30d", 0.0),
            "news_sentiment": 0.0,
            "analyst_score": 50.0,
            "insider_buying": 0.0,
        }
        if oi_change is not None:
            out["oi_change"] = oi_change

        if news_text:
            scores = _analyzer.polarity_scores(news_text)
            out["news_sentiment"] = scores.get("compound", 0.0) * 100

        # Proxy analyst score from fundamental momentum
        roe = fundamentals.get("roe", 0) or 0
        pat_cagr = fundamentals.get("pat_cagr_3y", 0) or 0
        out["analyst_score"] = min(100, max(0, 50 + roe * 0.5 + pat_cagr * 0.3))

        # Institutional accumulation proxy
        vol_trend = technical.get("volume_trend", 1.0)
        if vol_trend > 1.3 and technical.get("ret_1m", 0) > 0:
            out["insider_buying"] = 1.0

        # Beta is computed by the technical engine; surface it so the
        # beta_curve sentiment factor is actually scored (was always neutral).
        beta = technical.get("beta")
        if beta is not None:
            out["beta"] = beta

        return out
