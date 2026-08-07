"""Strategy weight matrices per Layer 2 spec."""

from app.engines.extended_strategies import EXTENDED_STRATEGIES, EXTENDED_STRATEGY_DESCRIPTIONS

STRATEGIES: dict[str, dict[str, float]] = {
    "value": {"fund": 0.60, "tech": 0.20, "sent": 0.20},
    "momentum": {"fund": 0.25, "tech": 0.60, "sent": 0.15},
    "growth": {"fund": 0.55, "tech": 0.25, "sent": 0.20},
    "swing": {"fund": 0.10, "tech": 0.80, "sent": 0.10},
    "quality": {"fund": 0.65, "tech": 0.15, "sent": 0.20},
    "dividend": {"fund": 0.60, "tech": 0.20, "sent": 0.20},
    "contrarian": {"fund": 0.50, "tech": 0.30, "sent": 0.20},
    "event": {"fund": 0.30, "tech": 0.30, "sent": 0.40},
}

ALL_STRATEGIES: dict[str, dict[str, float]] = {**STRATEGIES, **EXTENDED_STRATEGIES}

STRATEGY_DESCRIPTIONS: dict[str, str] = {
    "value": "Undervalued stocks with strong fundamentals",
    "momentum": "Sustained price and earnings momentum",
    "growth": "GARP — growth at reasonable price",
    "swing": "Short-to-medium term price action (5-30 days)",
    "quality": "High-quality compounders with durable moats",
    "dividend": "High and sustainable dividend payers",
    "contrarian": "Beaten-down stocks with mean-reversion potential",
    "event": "Stocks with upcoming catalysts",
    **EXTENDED_STRATEGY_DESCRIPTIONS,
}

UNIVERSES: dict[str, dict[str, str]] = {
    "A": {"name": "Nifty 100", "file": "nifty100.csv", "description": "Top 100 by market cap"},
    "B": {"name": "Nifty Midcap 150", "file": "nifty_midcap150.csv", "description": "Rank 101-250"},
    "C": {"name": "Nifty Smallcap 250", "file": "nifty_smallcap250.csv", "description": "Rank 251-500"},
    "D": {"name": "Micro Cap", "file": "microcap.csv", "description": "Beyond Nifty 500, AMFI-listed"},
}

REGIME_HINTS: dict[str, dict[str, str]] = {
    "bull": {
        "overweight": "momentum, growth, alpha_discovery, multibagger, intraday_momentum",
        "underweight": "contrarian, dividend, low_volatility",
    },
    "sideways": {
        "overweight": "quality, dividend, long_term_compounders, low_volatility",
        "underweight": "swing, event, intraday_momentum",
    },
    "bear": {
        "overweight": "value, contrarian, low_volatility, long_term_compounders",
        "underweight": "momentum, growth, multibagger, intraday_momentum",
    },
}

DISCLAIMER = (
    "Signals for further due diligence only - not investment advice. "
    "Past performance does not guarantee future returns. Verify all data independently."
)


def blend_strategy_weights(
    strategies: list[str],
    custom_blend: dict[str, float] | None = None,
) -> dict[str, float]:
    """Equal blend of fund/tech/sent weights across selected strategies."""
    if not strategies:
        raise ValueError("At least one strategy required")
    if custom_blend:
        total = sum(custom_blend.values())
        blend = {k: v / total for k, v in custom_blend.items()}
    else:
        blend = {s: 1.0 / len(strategies) for s in strategies}

    out = {"fund": 0.0, "tech": 0.0, "sent": 0.0}
    for strat, w in blend.items():
        sw = ALL_STRATEGIES.get(strat)
        if not sw:
            raise ValueError(f"Unknown strategy: {strat}")
        for k in out:
            out[k] += w * sw[k]
    return out
