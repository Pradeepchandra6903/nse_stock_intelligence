"""Derive momentum, risk, probability, and verdict from factor scores."""

from typing import Any


def momentum_score(tech: dict[str, float], fund: dict[str, float]) -> float:
    """0-100 momentum from price action and earnings trend."""
    parts = [
        min(100, max(0, (tech.get("ret_6m") or 0) * 1.5)),
        min(100, max(0, tech.get("proximity_52w_high") or 50)),
        min(100, max(0, (tech.get("volume_trend") or 1) * 40)),
        min(100, max(0, (fund.get("pat_cagr_3y") or 0) * 2)),
    ]
    return round(sum(parts) / len(parts), 2)


def risk_score(tech: dict[str, float], fund: dict[str, float]) -> float:
    """0-100 where higher = riskier (invert for display if needed)."""
    risk = 30.0
    risk += min(30, (fund.get("debt_to_equity") or 0) * 5)
    risk += min(25, (fund.get("promoter_pledging") or 0) * 0.5)
    risk += min(20, (tech.get("atr_pct") or 3) * 3)
    risk += min(15, max(0, (tech.get("beta") or 1) - 1) * 20)
    if fund.get("ocf_negative_years", 0) >= 2:
        risk += 10
    return round(min(100, risk), 2)


def swing_probability(tech: dict[str, float], setup: dict[str, Any]) -> float:
    rsi = tech.get("rsi_14", 50) or 50
    in_zone = 1.0 if 40 <= rsi <= 65 else 0.0
    vol = 1.0 if (tech.get("volume_trend") or 1) > 1.2 else 0.0
    breakout = 1.0 if tech.get("breakout") else 0.0
    setup_boost = {"breakout": 0.2, "pullback": 0.15, "squeeze": 0.1, "reversal": 0.1}.get(
        setup.get("label", ""), 0.0
    )
    prob = in_zone * 0.35 + vol * 0.25 + breakout * 0.25 + setup_boost + (setup.get("smc_score", 50) / 100) * 0.15
    return round(min(100, prob * 100), 2)


def multibagger_probability(fund: dict[str, float], tech: dict[str, float]) -> float:
    prob = 0.0
    if (fund.get("pat_cagr_3y") or 0) > 25:
        prob += 0.3
    if (fund.get("roe") or 0) > 20:
        prob += 0.2
    if (tech.get("ret_6m") or 0) > 30:
        prob += 0.25
    if (tech.get("volume_trend") or 1) > 1.2:
        prob += 0.15
    if (fund.get("revenue_cagr_3y") or 0) > 20:
        prob += 0.1
    return round(min(100, prob * 100), 2)


def verdict(
    composite: float,
    risk: float,
    warnings: list[str],
    percentile: float | None = None,
) -> str:
    """Buy/hold/sell call.

    Composite scores are percentile-blended and realistically top out around
    60-65, so a fixed ``>= 75`` BUY gate never fires. When ``percentile`` (the
    stock's composite rank within the current scan, 0-100) is supplied we use a
    scan-relative model: the strongest names with acceptable risk earn BUY, the
    weakest earn SELL, the rest HOLD. A modest absolute floor prevents calling
    BUY when the whole universe is weak.
    """
    if warnings and any("HIGH PLEDGING" in w for w in warnings):
        return "AVOID"

    if percentile is not None:
        if risk > 78:
            return "SELL"
        if percentile >= 80 and risk < 62 and composite >= 52:
            return "BUY"
        if percentile <= 25 or composite < 42:
            return "SELL"
        return "HOLD"

    # Absolute fallback (used for direct calls / tests without a scan context).
    if composite >= 75 and risk < 55:
        return "BUY"
    if composite >= 60 and risk < 65:
        return "HOLD"
    if composite < 45 or risk > 75:
        return "SELL"
    return "HOLD"
