"""Technical engine tests."""

import numpy as np
import pandas as pd

from app.engines.technical_engine import TechnicalEngine


def test_compute_indicators():
    n = 300
    dates = pd.date_range("2023-01-01", periods=n, freq="B")
    np.random.seed(42)
    close = 100 + np.cumsum(np.random.randn(n) * 0.5)
    df = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.random.randint(100000, 500000, n),
        }
    )
    engine = TechnicalEngine()
    out = engine.compute(df)
    assert "rsi_14" in out
    assert "cmp" in out
    assert out["cmp"] > 0
