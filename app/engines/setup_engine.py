"""Classify technical setups for swing and momentum strategies."""

from typing import Any


def classify_setup(tech: dict[str, float], smc: dict[str, Any]) -> dict[str, Any]:
    """Return setup label and confidence 0-100."""
    if not tech:
        return {"label": "none", "confidence": 0.0}

    rsi = tech.get("rsi_14", 50) or 50
    atr_pct = tech.get("atr_pct", 3) or 3
    vol_trend = tech.get("volume_trend", 1) or 1
    proximity = tech.get("proximity_52w_high", 50) or 50
    bb_width = tech.get("bb_width_pct")
    signals = smc.get("signals", [])

    # Breakout
    if tech.get("breakout") or proximity >= 98:
        return {"label": "breakout", "confidence": min(100, 60 + vol_trend * 15)}

    # Volatility squeeze → breakout potential
    if bb_width is not None and bb_width < 8 and 45 <= rsi <= 55:
        return {"label": "squeeze", "confidence": 70.0}

    # Pullback in uptrend
    if tech.get("above_ema_200") and 40 <= rsi <= 55 and proximity > 70:
        return {"label": "pullback", "confidence": 65.0}

    # Reversal
    if "liquidity_sweep" in signals or "stop_hunt_reversal" in signals:
        return {"label": "reversal", "confidence": 72.0}

    # Momentum continuation
    if tech.get("ret_6m", 0) and tech["ret_6m"] > 15 and tech.get("macd_bullish"):
        return {"label": "momentum_continuation", "confidence": 68.0}

    if atr_pct > 6:
        return {"label": "high_volatility", "confidence": 40.0}

    return {"label": "consolidation", "confidence": 45.0}
