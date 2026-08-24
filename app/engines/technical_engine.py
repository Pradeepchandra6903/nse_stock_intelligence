"""Technical indicator computation using pandas-ta."""

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import pandas_ta as ta
except ImportError:
    ta = None


class TechnicalEngine:
    def compute(self, df: pd.DataFrame) -> dict[str, float]:
        if df.empty or len(df) < 50:
            return {}

        df = df.sort_values("date").copy()
        orig_index = df.index
        close = df["close"]
        high = df["high"]
        low = df["low"]
        volume = df["volume"]

        out: dict[str, float] = {}

        if ta:
            df["rsi_14"] = ta.rsi(close, length=14)
            macd = ta.macd(close, fast=12, slow=26, signal=9)
            if macd is not None and not macd.empty:
                df = pd.concat([df, macd], axis=1)
            df["atr_14"] = ta.atr(high, low, close, length=14)
            df["ema_20"] = ta.ema(close, length=20)
            df["ema_50"] = ta.ema(close, length=50)
            df["ema_200"] = ta.ema(close, length=200)
            df["vol_ma_20"] = ta.sma(volume, length=20)
            df["vol_ma_50"] = ta.sma(volume, length=50)
            bb = ta.bbands(close, length=20, std=2)
            if bb is not None and not bb.empty:
                df = pd.concat([df, bb], axis=1)
            adx_df = ta.adx(high, low, close, length=14)
            if adx_df is not None and not adx_df.empty:
                df = pd.concat([df, adx_df], axis=1)
            st = ta.supertrend(high, low, close, length=10, multiplier=3)
            if st is not None and not st.empty:
                df = pd.concat([df, st], axis=1)
            try:
                ich = ta.ichimoku(high, low, close)
                if ich is not None:
                    if isinstance(ich, tuple):
                        for part in ich:
                            if part is not None and not part.empty:
                                df = pd.concat([df, part], axis=1)
                    elif not ich.empty:
                        df = pd.concat([df, ich], axis=1)
            except Exception:
                logger.debug("Ichimoku skipped for symbol")
            # Some indicators (e.g. Ichimoku) append forward-projected rows with
            # null OHLCV; restrict back to the original bars so df.iloc[-1] is real.
            df = df.loc[orig_index]
        else:
            df["rsi_14"] = self._rsi(close, 14)
            df["ema_20"] = close.ewm(span=20).mean()
            df["ema_50"] = close.ewm(span=50).mean()
            df["ema_200"] = close.ewm(span=200).mean()
            df["atr_14"] = (high - low).rolling(14).mean()
            df["vol_ma_20"] = volume.rolling(20).mean()
            df["vol_ma_50"] = volume.rolling(50).mean()

        last = df.iloc[-1]
        cmp = float(last["close"])

        def _safe(val, default=np.nan) -> float:
            if val is None or (isinstance(val, float) and np.isnan(val)):
                return default
            try:
                return float(val)
            except (TypeError, ValueError):
                return default

        out["cmp"] = cmp
        out["rsi_14"] = _safe(last.get("rsi_14"))
        out["atr_14"] = _safe(last.get("atr_14"))
        out["atr_pct"] = out["atr_14"] / cmp * 100 if cmp else np.nan
        out["ema_20"] = _safe(last.get("ema_20"))
        out["ema_50"] = _safe(last.get("ema_50"))
        out["ema_200"] = _safe(last.get("ema_200"))
        out["above_ema_200"] = 1.0 if cmp > out.get("ema_200", cmp) else 0.0

        # Momentum
        if len(df) >= 126:
            out["ret_6m"] = (cmp / float(df["close"].iloc[-126]) - 1) * 100
        if len(df) >= 21:
            out["ret_1m"] = (cmp / float(df["close"].iloc[-21]) - 1) * 100

        high_52 = float(df["high"].tail(252).max()) if len(df) >= 252 else float(high.max())
        low_52 = float(df["low"].tail(252).min()) if len(df) >= 252 else float(low.min())
        out["high_52w"] = high_52
        out["low_52w"] = low_52
        out["proximity_52w_high"] = cmp / high_52 * 100 if high_52 else np.nan

        # Volume trend
        v20 = _safe(last.get("vol_ma_20"), 0.0)
        v50 = _safe(last.get("vol_ma_50"), 0.0)
        out["volume_trend"] = v20 / v50 if v50 else 1.0

        # MACD signal
        macd_col = [c for c in df.columns if "MACD" in c.upper() and "h" not in c.lower()]
        if macd_col:
            macd_val = _safe(last[macd_col[0]], 0.0)
            out["macd_bullish"] = 1.0 if macd_val > 0 else 0.0
        else:
            out["macd_bullish"] = 0.0

        # Breakout: close near 20-day high with volume surge
        high_20 = float(df["high"].tail(20).max())
        out["breakout"] = 1.0 if cmp >= high_20 * 0.98 and out["volume_trend"] > 1.2 else 0.0

        # Support / resistance for output engine
        out["support"] = float(df["low"].tail(20).min())
        out["resistance"] = float(df["high"].tail(20).max())

        # Beta vs Nifty proxy (use own vol if index unavailable)
        returns = close.pct_change().dropna()
        out["beta"] = float(returns.std() * np.sqrt(252) / 0.015) if len(returns) > 20 else 1.0

        # Avg daily value
        out["avg_daily_value"] = float((close * volume).tail(20).mean())

        # VWAP (session proxy on daily: typical price * volume cumulative)
        typical = (high + low + close) / 3
        cum_vol = volume.cumsum().replace(0, np.nan)
        vwap_series = (typical * volume).cumsum() / cum_vol
        out["vwap"] = _safe(vwap_series.iloc[-1])
        out["above_vwap"] = 1.0 if cmp > (out.get("vwap") or cmp) else 0.0

        # Bollinger
        bb_upper = _safe(last.get("BBU_20_2.0") or last.get("BBU_20_2"))
        bb_lower = _safe(last.get("BBL_20_2.0") or last.get("BBL_20_2"))
        bb_mid = _safe(last.get("BBM_20_2.0") or last.get("BBM_20_2"))
        if bb_upper and bb_lower and bb_mid:
            out["bb_upper"] = bb_upper
            out["bb_lower"] = bb_lower
            out["bb_width_pct"] = (bb_upper - bb_lower) / bb_mid * 100 if bb_mid else np.nan

        # ADX
        adx_col = next((c for c in df.columns if "ADX" in c.upper()), None)
        if adx_col:
            out["adx_14"] = _safe(last[adx_col])

        # Supertrend direction
        st_col = next((c for c in df.columns if "SUPERTd" in c.upper() or "SUPERT_10" in c), None)
        if st_col:
            out["supertrend_bullish"] = 1.0 if _safe(last[st_col], 0) > 0 else 0.0

        # Fibonacci retracement (swing high/low 60 bars)
        swing_h = float(high.tail(60).max())
        swing_l = float(low.tail(60).min())
        diff = swing_h - swing_l
        if diff > 0:
            out["fib_382"] = swing_h - 0.382 * diff
            out["fib_500"] = swing_h - 0.5 * diff
            out["fib_618"] = swing_h - 0.618 * diff

        # Volume profile proxy: POC = price bin with max volume (last 60 bars)
        tail = df.tail(60)
        if len(tail) >= 10:
            bins = pd.cut(tail["close"], bins=12)
            vol_by_bin = tail.groupby(bins, observed=True)["volume"].sum()
            if not vol_by_bin.empty:
                poc_bin = vol_by_bin.idxmax()
                out["volume_poc"] = float(poc_bin.mid) if hasattr(poc_bin, "mid") else cmp

        return out

    @staticmethod
    def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta = series.diff()
        gain = delta.clip(lower=0).rolling(period).mean()
        loss = (-delta.clip(upper=0)).rolling(period).mean()
        rs = gain / loss.replace(0, np.nan)
        return 100 - (100 / (1 + rs))
