"""Unit tests for scoring engine."""

import pandas as pd

from app.engines.scoring_engine import ScoringEngine
from app.utils import percentile_score


def test_percentile_score_higher_better():
    series = pd.Series([1, 2, 3, 4, 5])
    assert percentile_score(series, 5, inverse=False) == 80.0


def test_percentile_score_inverse():
    series = pd.Series([10, 20, 30, 40, 50])
    # Lowest value should score highest when inverse=True
    assert percentile_score(series, 10, inverse=True) == 100.0


def test_scoring_engine_returns_ranked():
    engine = ScoringEngine()
    symbols = ["A", "B", "C"]
    fundamentals = {
        "A": {"roe": 20, "pe": 15, "pat_cagr_3y": 10},
        "B": {"roe": 15, "pe": 20, "pat_cagr_3y": 5},
        "C": {"roe": 25, "pe": 10, "pat_cagr_3y": 15},
    }
    technicals = {
        "A": {"ret_6m": 10, "ret_1m": 2, "rsi_14": 55, "proximity_52w_high": 90},
        "B": {"ret_6m": 5, "ret_1m": 1, "rsi_14": 50, "proximity_52w_high": 70},
        "C": {"ret_6m": 20, "ret_1m": 5, "rsi_14": 60, "proximity_52w_high": 95},
    }
    sentiments = {s: {"fii_net_30d": 1, "dii_net_30d": 1} for s in symbols}
    df = engine.score_universe(symbols, fundamentals, technicals, sentiments, ["momentum"])
    assert len(df) == 3
    assert "composite_score" in df.columns
    assert df.iloc[0]["composite_score"] >= df.iloc[-1]["composite_score"]
