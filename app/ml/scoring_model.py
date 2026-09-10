"""ML-based stock scoring using XGBoost / LightGBM."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import xgboost as xgb
except ImportError:
    xgb = None

try:
    import lightgbm as lgb
except ImportError:
    lgb = None


class MLScoringEngine:
    """Hybrid quant score: rule-based label proxy + gradient boosting."""

    def __init__(self, model_path: Path | None = None) -> None:
        self.model_path = model_path
        self._model = None

    def fit(self, features: pd.DataFrame, labels: pd.Series) -> None:
        """Train on historical forward returns or composite scores."""
        X = features.fillna(0).values
        y = labels.values
        if xgb is not None:
            self._model = xgb.XGBRegressor(
                n_estimators=100, max_depth=4, learning_rate=0.1, objective="reg:squarederror"
            )
            self._model.fit(X, y)
        elif lgb is not None:
            self._model = lgb.LGBMRegressor(n_estimators=100, max_depth=4)
            self._model.fit(X, y)
        else:
            logger.warning("No ML backend available; using heuristic scores")
            self._model = None

    def predict_scores(self, features: pd.DataFrame) -> pd.Series:
        if self._model is None:
            return self._heuristic_scores(features)
        X = features.fillna(0).values
        preds = self._model.predict(X)
        # Normalize to 0-100
        preds = (preds - preds.min()) / (preds.max() - preds.min() + 1e-9) * 100
        return pd.Series(preds, index=features.index)

    def _heuristic_scores(self, features: pd.DataFrame) -> pd.Series:
        """Fallback when no trained model."""
        score = (
            features.get("ret_6m", 0) * 0.3
            + features.get("roe", 0) * 0.3
            + (100 - features.get("pe", 50).clip(0, 100)) * 0.2
            + features.get("proximity_52w_high", 50) * 0.2
        )
        return score.clip(0, 100)

    def multibagger_probability(self, features: pd.DataFrame) -> pd.Series:
        """Estimate multibagger probability from growth + momentum features."""
        prob = (
            (features.get("pat_cagr_3y", 0) > 25).astype(float) * 0.3
            + (features.get("ret_6m", 0) > 30).astype(float) * 0.3
            + (features.get("roe", 0) > 20).astype(float) * 0.2
            + (features.get("volume_trend", 1) > 1.2).astype(float) * 0.2
        )
        return (prob * 100).clip(0, 100)

    def swing_probability(self, features: pd.DataFrame) -> pd.Series:
        rsi = features.get("rsi_14", 50)
        in_zone = ((rsi >= 40) & (rsi <= 65)).astype(float)
        breakout = (features.get("volume_trend", 1) > 1.2).astype(float)
        return ((in_zone * 0.5 + breakout * 0.5) * 100).clip(0, 100)
