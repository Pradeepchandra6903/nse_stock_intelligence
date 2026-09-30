"""Tests for Phase 2 engines."""

import pandas as pd

from app.engines.score_derivation import momentum_score, risk_score, verdict
from app.engines.setup_engine import classify_setup
from app.engines.smc_engine import SMCEngine


def test_momentum_and_risk_scores():
    tech = {"ret_6m": 20, "proximity_52w_high": 90, "volume_trend": 1.3, "atr_pct": 4, "beta": 1.1}
    fund = {"pat_cagr_3y": 15, "debt_to_equity": 0.5, "promoter_pledging": 10}
    assert momentum_score(tech, fund) > 50
    assert 0 < risk_score(tech, fund) < 100
    assert verdict(80, 40, []) == "BUY"


def test_smc_engine_returns_score():
    dates = pd.date_range("2024-01-01", periods=80, freq="D")
    n = 80
    df = pd.DataFrame({
        "date": dates,
        "open": range(100, 100 + n),
        "high": range(101, 101 + n),
        "low": range(99, 99 + n),
        "close": range(100, 100 + n),
        "volume": [1000] * n,
    })
    out = SMCEngine().analyze(df)
    assert "smc_score" in out
    assert 0 <= out["smc_score"] <= 100


def test_setup_classification():
    tech = {"breakout": 1.0, "rsi_14": 55, "proximity_52w_high": 99, "volume_trend": 1.3}
    setup = classify_setup(tech, {"signals": []})
    assert setup["label"] in ("breakout", "momentum_continuation", "consolidation")
