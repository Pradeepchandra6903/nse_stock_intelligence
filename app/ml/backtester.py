"""Strategy backtesting engine."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class BacktestResult:
    cagr: float
    sharpe: float
    win_rate: float
    max_drawdown: float
    volatility: float
    alpha: float
    beta: float
    total_trades: int


class Backtester:
    """Simple long-only backtest on ranked universe rebalancing monthly."""

    def run(
        self,
        price_data: dict[str, pd.DataFrame],
        ranked_symbols_by_date: dict[pd.Timestamp, list[str]],
        top_n: int = 10,
        years: int = 5,
    ) -> BacktestResult:
        if not price_data or not ranked_symbols_by_date:
            return BacktestResult(0, 0, 0, 0, 0, 0, 1, 0)

        # Build equal-weight portfolio returns
        all_dates = sorted(ranked_symbols_by_date.keys())
        if len(all_dates) < 2:
            return BacktestResult(0, 0, 0, 0, 0, 0, 1, 0)

        portfolio_returns = []
        wins = 0
        trades = 0

        for i in range(1, len(all_dates)):
            prev_date, curr_date = all_dates[i - 1], all_dates[i]
            syms = ranked_symbols_by_date[prev_date][:top_n]
            period_rets = []
            for sym in syms:
                df = price_data.get(sym)
                if df is None or df.empty:
                    continue
                df = df.set_index("date") if "date" in df.columns else df
                try:
                    p0 = df.loc[df.index <= prev_date, "close"].iloc[-1]
                    p1 = df.loc[df.index <= curr_date, "close"].iloc[-1]
                    ret = (p1 - p0) / p0
                    period_rets.append(ret)
                    trades += 1
                    if ret > 0:
                        wins += 1
                except (IndexError, KeyError):
                    continue
            if period_rets:
                portfolio_returns.append(np.mean(period_rets))

        if not portfolio_returns:
            return BacktestResult(0, 0, 0, 0, 0, 0, 1, 0)

        rets = np.array(portfolio_returns)
        cum = np.cumprod(1 + rets)
        total_return = cum[-1] - 1
        n_periods = len(rets)
        cagr = (1 + total_return) ** (12 / max(n_periods, 1)) - 1
        vol = rets.std() * np.sqrt(12)
        sharpe = (rets.mean() * 12) / (vol + 1e-9)
        dd = (cum / np.maximum.accumulate(cum) - 1).min()
        win_rate = wins / trades if trades else 0

        return BacktestResult(
            cagr=round(cagr * 100, 2),
            sharpe=round(sharpe, 2),
            win_rate=round(win_rate * 100, 2),
            max_drawdown=round(dd * 100, 2),
            volatility=round(vol * 100, 2),
            alpha=round(rets.mean() * 12 * 100, 2),
            beta=1.0,
            total_trades=trades,
        )
