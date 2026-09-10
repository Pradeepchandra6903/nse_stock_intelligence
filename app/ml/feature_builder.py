"""Build ML feature matrix from factor scores."""

import pandas as pd


class FeatureBuilder:
    def build(
        self,
        fundamentals: dict[str, dict],
        technicals: dict[str, dict],
        sentiments: dict[str, dict],
    ) -> pd.DataFrame:
        rows = []
        all_symbols = set(fundamentals) | set(technicals) | set(sentiments)
        for sym in all_symbols:
            f = fundamentals.get(sym, {})
            t = technicals.get(sym, {})
            s = sentiments.get(sym, {})
            rows.append(
                {
                    "symbol": sym,
                    "roe": f.get("roe", 0),
                    "pe": f.get("pe", 0),
                    "debt_to_equity": f.get("debt_to_equity", 0),
                    "pat_cagr_3y": f.get("pat_cagr_3y", 0),
                    "ret_6m": t.get("ret_6m", 0),
                    "rsi_14": t.get("rsi_14", 50),
                    "proximity_52w_high": t.get("proximity_52w_high", 50),
                    "volume_trend": t.get("volume_trend", 1),
                    "fii_net": s.get("fii_net_30d", 0),
                    "news_sentiment": s.get("news_sentiment", 0),
                }
            )
        return pd.DataFrame(rows).set_index("symbol")
