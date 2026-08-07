"""Extended strategy presets — fully wired into the scan pipeline."""

EXTENDED_STRATEGIES: dict[str, dict[str, float]] = {
    "low_volatility": {"fund": 0.40, "tech": 0.40, "sent": 0.20},
    "alpha_discovery": {"fund": 0.35, "tech": 0.45, "sent": 0.20},
    "sector_rotation": {"fund": 0.25, "tech": 0.35, "sent": 0.40},
    "ai_quant_hybrid": {"fund": 0.40, "tech": 0.35, "sent": 0.25},
    "long_term_compounders": {"fund": 0.70, "tech": 0.10, "sent": 0.20},
    "intraday_momentum": {"fund": 0.05, "tech": 0.85, "sent": 0.10},
    "positional_trading": {"fund": 0.20, "tech": 0.65, "sent": 0.15},
    "multibagger": {"fund": 0.45, "tech": 0.40, "sent": 0.15},
}

EXTENDED_STRATEGY_DESCRIPTIONS: dict[str, str] = {
    "low_volatility": "Stable stocks with low beta and consistent returns",
    "alpha_discovery": "Stocks with high alpha potential across factors",
    "sector_rotation": "Capitalize on sector momentum and rotation cycles",
    "ai_quant_hybrid": "Balanced quant blend of fundamentals, technicals, and sentiment",
    "long_term_compounders": "High-quality businesses for multi-year compounding",
    "intraday_momentum": "High-velocity intraday price movers",
    "positional_trading": "Medium-term positional trades (1-3 months)",
    "multibagger": "Small/mid-caps with potential for outsized returns",
}
