"""Deep-value institutional screen — pure filter logic (no I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from statistics import median
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

_ROW_LABEL_KEY = "Unnamed: 0"


def pct_below_high(current_price: float, period_high: float) -> float:
    """Percent the current price sits below a period high (0 = at the high)."""
    if period_high <= 0:
        raise ValueError("period_high must be positive")
    return (1.0 - current_price / period_high) * 100.0


def is_corrected_from_high(
    current_price: float,
    period_high: float,
    min_correction_pct: float = 30.0,
) -> bool:
    """True when the stock has corrected at least `min_correction_pct` from the high."""
    return pct_below_high(current_price, period_high) >= min_correction_pct


def _find_row(quarterly_rows: list[dict[str, str]], label: str) -> dict[str, str] | None:
    """Find a quarterly row whose label starts with `label` (Screener adds \xa0+ suffixes)."""
    for row in quarterly_rows:
        raw = str(row.get(_ROW_LABEL_KEY, "")).replace("\xa0", " ").strip()
        if raw.startswith(label):
            return row
    return None


def _quarter_columns(row: dict[str, str]) -> list[tuple[datetime, str]]:
    """Parse 'Mon YYYY' column keys into sorted (date, key) pairs."""
    out: list[tuple[datetime, str]] = []
    for key in row:
        if key == _ROW_LABEL_KEY:
            continue
        try:
            out.append((datetime.strptime(key, "%b %Y"), key))
        except ValueError:
            continue
    return sorted(out)


def _to_number(raw: str) -> float | None:
    try:
        return float(str(raw).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def latest_quarter_yoy(quarterly_rows: list[dict[str, str]], label: str) -> float | None:
    """YoY growth % for the latest quarter of a row (e.g. 'Sales', 'Net Profit').

    Returns None when the row, the latest quarter, or the same quarter a year
    earlier is missing, or the prior-year base is zero.
    """
    row = _find_row(quarterly_rows, label)
    if row is None:
        return None

    columns = _quarter_columns(row)
    if not columns:
        return None

    latest_date, latest_key = columns[-1]
    prior_key = None
    for date, key in columns:
        if date.year == latest_date.year - 1 and date.month == latest_date.month:
            prior_key = key
            break
    if prior_key is None:
        return None

    latest = _to_number(row[latest_key])
    prior = _to_number(row[prior_key])
    if latest is None or prior is None or prior == 0:
        return None
    return (latest - prior) / abs(prior) * 100.0


def has_positive_yoy_quarter(quarterly_rows: list[dict[str, str]]) -> bool:
    """True when the latest quarter grew YoY in BOTH sales and net profit."""
    sales = latest_quarter_yoy(quarterly_rows, "Sales")
    profit = latest_quarter_yoy(quarterly_rows, "Net Profit")
    return sales is not None and profit is not None and sales > 0 and profit > 0


def _row_series(row: dict[str, str]) -> list[float]:
    """Numeric values of a row ordered by quarter date; drops unparseable cells."""
    out: list[float] = []
    for _, key in _quarter_columns(row):
        value = _to_number(row[key])
        if value is not None:
            out.append(value)
    return out


def fii_dii_combined_series(shareholding_rows: list[dict[str, str]]) -> list[float]:
    """FII + DII holding % per quarter, oldest first. Empty when either row is missing."""
    fii_row = _find_row(shareholding_rows, "FIIs")
    dii_row = _find_row(shareholding_rows, "DIIs")
    if fii_row is None or dii_row is None:
        return []

    fii = _row_series(fii_row)
    dii = _row_series(dii_row)
    if len(fii) != len(dii):
        n = min(len(fii), len(dii))
        fii, dii = fii[-n:], dii[-n:]
    return [f + d for f, d in zip(fii, dii)]


def is_institutional_holding_rising(
    shareholding_rows: list[dict[str, str]],
    quarters: int = 2,
) -> bool:
    """True when combined FII+DII holding rose in each of the last `quarters` steps."""
    series = fii_dii_combined_series(shareholding_rows)
    if len(series) < quarters + 1:
        return False
    tail = series[-(quarters + 1):]
    return all(later > earlier for earlier, later in zip(tail, tail[1:]))


def median_pe(historical_pe: list[float]) -> float | None:
    """Median of positive historical PE values; None when no usable data."""
    positive = [pe for pe in historical_pe if pe > 0]
    if not positive:
        return None
    return float(median(positive))


def is_pe_attractive(current_pe: float | None, historical_pe: list[float]) -> bool:
    """True when current PE is strictly below its own historical median."""
    if current_pe is None or current_pe <= 0:
        return False
    hist_median = median_pe(historical_pe)
    if hist_median is None:
        return False
    return current_pe < hist_median


def has_future_scope(
    fundamentals: dict[str, float],
    min_revenue_cagr: float = 10.0,
    min_pat_cagr: float = 10.0,
    min_roce: float = 15.0,
) -> bool:
    """Future-scope proxy: sustained growth (3Y CAGR) plus high capital efficiency.

    Expects FundamentalEngine.parse() output keys: revenue_cagr_3y, pat_cagr_3y, roce.
    Missing fields fail closed.
    """
    revenue = fundamentals.get("revenue_cagr_3y")
    pat = fundamentals.get("pat_cagr_3y")
    roce = fundamentals.get("roce")
    if revenue is None or pat is None or roce is None:
        return False
    return revenue >= min_revenue_cagr and pat >= min_pat_cagr and roce >= min_roce


def period_high_from_history(price_df: pd.DataFrame | None, years: int = 5) -> float | None:
    """Max 'high' within the trailing `years` window of an OHLCV DataFrame."""
    import pandas as pd

    if price_df is None or price_df.empty or "high" not in price_df.columns:
        return None

    df = price_df
    if "date" in df.columns:
        latest = df["date"].max()
        cutoff = latest - pd.DateOffset(years=years)
        df = df[df["date"] >= cutoff]

    if df.empty:
        return None
    return float(df["high"].max())


@dataclass
class ScreenInput:
    """All data needed to screen one stock. Missing pieces fail closed."""

    symbol: str
    current_price: float
    period_high: float
    current_pe: float | None = None
    historical_pe: list[float] = field(default_factory=list)
    quarterly_rows: list[dict[str, str]] = field(default_factory=list)
    shareholding_rows: list[dict[str, str]] = field(default_factory=list)
    fundamentals: dict[str, float] = field(default_factory=dict)
    price_date: str | None = None
    period_high_date: str | None = None


@dataclass
class ScreenResult:
    symbol: str
    passed: bool
    criteria: dict[str, bool]
    correction_pct: float | None = None
    current_price: float | None = None
    price_date: str | None = None
    period_high: float | None = None
    period_high_date: str | None = None

    @property
    def failed_criteria(self) -> list[str]:
        return [name for name, ok in self.criteria.items() if not ok]

    @property
    def passed_criteria(self) -> list[str]:
        return [name for name, ok in self.criteria.items() if ok]


def screen_stock(
    data: ScreenInput,
    min_correction_pct: float = 30.0,
    min_holding_rise_quarters: int = 2,
    required_criteria: int = 5,
) -> ScreenResult:
    """Run all five deep-value criteria; pass when at least `required_criteria` hold."""
    correction = pct_below_high(data.current_price, data.period_high)
    criteria = {
        "corrected_from_high": correction >= min_correction_pct,
        "pe_attractive": is_pe_attractive(data.current_pe, data.historical_pe),
        "quarterly_growth": has_positive_yoy_quarter(data.quarterly_rows),
        "institutional_rising": is_institutional_holding_rising(
            data.shareholding_rows, min_holding_rise_quarters
        ),
        "future_scope": has_future_scope(data.fundamentals),
    }
    passed_count = sum(criteria.values())
    return ScreenResult(
        symbol=data.symbol,
        passed=passed_count >= required_criteria,
        criteria=criteria,
        correction_pct=correction,
        current_price=data.current_price,
        price_date=data.price_date,
        period_high=data.period_high,
        period_high_date=data.period_high_date,
    )
