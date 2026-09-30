"""ML module tests."""

import pandas as pd

from app.ml.portfolio_optimizer import PortfolioOptimizer
from app.ml.scoring_model import MLScoringEngine


def test_heuristic_ml_scores():
    engine = MLScoringEngine()
    features = pd.DataFrame(
        {"ret_6m": [10, 20], "roe": [15, 25], "pe": [20, 15], "proximity_52w_high": [80, 90]},
        index=["A", "B"],
    )
    scores = engine.predict_scores(features)
    assert len(scores) == 2
    assert scores.max() <= 100


def test_portfolio_equal_weight():
    opt = PortfolioOptimizer()
    alloc = opt.equal_weight(["A", "B"], {"A": "IT", "B": "IT"})
    assert abs(sum(a.weight for a in alloc) - 1.0) < 0.01
