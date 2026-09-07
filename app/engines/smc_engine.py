"""Smart Money Concepts heuristics (order blocks, BOS/CHOCH, FVG, sweeps)."""

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class SMCEngine:
    def analyze(self, df: pd.DataFrame) -> dict[str, Any]:
        if df.empty or len(df) < 30:
            return {"smc_score": 50.0, "signals": []}

        df = df.sort_values("date").tail(120).copy()
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        close = df["close"].astype(float)
        volume = df["volume"].astype(float)

        signals: list[str] = []
        score = 50.0

        # Swing highs/lows for structure
        swing_high = float(high.rolling(5, center=True).max().iloc[-10:-1].max())
        swing_low = float(low.rolling(5, center=True).min().iloc[-10:-1].min())
        last_close = float(close.iloc[-1])

        # BOS — break of structure (bullish)
        if last_close > swing_high * 1.002:
            signals.append("BOS_bullish")
            score += 12

        # CHOCH — change of character (bearish break below swing low)
        if last_close < swing_low * 0.998:
            signals.append("CHOCH_bearish")
            score -= 10

        # Order block proxy: last down candle before strong up move
        if len(df) >= 10:
            ret3 = close.pct_change(3).iloc[-1]
            prior_red = close.iloc[-4] < close.iloc[-5] if len(close) > 5 else False
            if prior_red and ret3 > 0.03:
                signals.append("order_block_bull")
                score += 8

        # Fair value gap: gap between candle i low and i-2 high
        if len(df) >= 3:
            gap = float(low.iloc[-1]) - float(high.iloc[-3])
            if gap > 0:
                signals.append("FVG_bull")
                score += 6

        # Liquidity sweep: wick below recent low then close above
        recent_low = float(low.tail(20).min())
        last_low = float(low.iloc[-1])
        if last_low < recent_low * 0.995 and last_close > recent_low:
            signals.append("liquidity_sweep")
            score += 10

        # Stop hunt proxy: long lower wick
        body = abs(float(close.iloc[-1]) - float(df["open"].iloc[-1]))
        lower_wick = float(min(close.iloc[-1], df["open"].iloc[-1])) - last_low
        if body > 0 and lower_wick > body * 2:
            signals.append("stop_hunt_reversal")
            score += 5

        # Volume confirmation
        vol_ma = volume.tail(20).mean()
        if volume.iloc[-1] > vol_ma * 1.5:
            score += 5

        return {
            "smc_score": round(min(100, max(0, score)), 2),
            "signals": signals,
            "swing_high": swing_high,
            "swing_low": swing_low,
        }
