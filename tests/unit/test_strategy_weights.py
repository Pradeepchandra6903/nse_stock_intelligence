"""Strategy weight tests."""

from app.engines.strategy_weights import STRATEGIES, blend_strategy_weights


def test_all_strategies_defined():
    assert len(STRATEGIES) == 8


def test_blend_equal_weights():
    w = blend_strategy_weights(["value", "momentum"])
    assert abs(sum(w.values()) - 1.0) < 0.01
