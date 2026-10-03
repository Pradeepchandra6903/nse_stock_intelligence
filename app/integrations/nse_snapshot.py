"""Pure parsers for NSE market files. No network."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

_SYMBOL_ALIASES = ("SYMBOL", "Symbol", "symbol", "TCKRSYMB")
_SERIES_ALIASES = ("SERIES", "Series")
_DELIVERY_PCT_ALIASES = ("DELIV_PER", "DELIVPER", "%DLYQTTOTRADEDQTY")
_DELIVERY_QTY_ALIASES = ("DELIV_QTY", "DELIVERABLEQTY")
_FUT_INSTRUMENTS = {"FUTSTK", "STF"}
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d-%b-%y")
_PARTICIPANTS = {"FII": "fii", "FPI": "fii", "DII": "dii", "PRO": "pro", "CLIENT": "client"}


def _header_key(name: object) -> str:
    return str(name).replace(" ", "").replace(".", "").upper()


def _find_column(frame: pd.DataFrame, aliases: tuple[str, ...]) -> str | None:
    lookup = {_header_key(col): col for col in frame.columns}
    for alias in aliases:
        found = lookup.get(_header_key(alias))
        if found is not None:
            return str(found)
    return None


def _to_float(value: object) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().replace(",", "").replace("%", "")
    if text == "" or text.upper() in {"-", "NAN", "NONE"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _clean_symbol(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().strip('"').upper()
    if not text or text in {"SYMBOL", "NAN", "NONE"}:
        return None
    return text


def _eq_rows(frame: pd.DataFrame) -> pd.DataFrame:
    series_col = _find_column(frame, _SERIES_ALIASES)
    if series_col is None:
        return frame
    series = frame[series_col].astype(str).str.replace(" ", "").str.upper()
    return frame.loc[series == "EQ"]


def _metric_by_symbol(frame: pd.DataFrame, value_aliases: tuple[str, ...]) -> dict[str, float]:
    if frame.empty:
        return {}
    symbol_col = _find_column(frame, _SYMBOL_ALIASES)
    value_col = _find_column(frame, value_aliases)
    if symbol_col is None or value_col is None:
        return {}
    out: dict[str, float] = {}
    for _, row in _eq_rows(frame).iterrows():
        symbol = _clean_symbol(row[symbol_col])
        value = _to_float(row[value_col])
        if symbol is not None and value is not None:
            out[symbol] = value
    return out


def delivery_pct_by_symbol(frame: pd.DataFrame) -> dict[str, float]:
    """Latest delivery percent for EQ rows. Header spaces are ignored."""
    return _metric_by_symbol(frame, _DELIVERY_PCT_ALIASES)


def delivery_qty_by_symbol(frame: pd.DataFrame) -> dict[str, float]:
    """Delivered share quantity for EQ rows."""
    return _metric_by_symbol(frame, _DELIVERY_QTY_ALIASES)


def ban_symbols(source: pd.DataFrame | list[Any]) -> set[str]:
    """F&O ban symbols from a frame or from nselib's symbol list."""
    if isinstance(source, pd.DataFrame):
        return _ban_from_frame(source)
    return _ban_from_values(list(source))


def _ban_from_values(values: list[Any]) -> set[str]:
    out: set[str] = set()
    for value in values:
        symbol = _clean_symbol(value)
        if symbol is not None:
            out.add(symbol)
    return out


def _ban_from_frame(frame: pd.DataFrame) -> set[str]:
    if frame.empty:
        return set()
    column = _find_column(frame, _SYMBOL_ALIASES)
    if column is None:
        column = str(frame.columns[1] if len(frame.columns) > 1 else frame.columns[0])
    return _ban_from_values(frame[column].tolist())


def session_candidates(today: date, lookback: int = 5) -> list[str]:
    """Trade-date strings, today first, walking back `lookback` calendar days."""
    return [(today - timedelta(days=offset)).strftime("%d-%m-%Y") for offset in range(lookback + 1)]


def _parse_day(value: object) -> date | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        for candidate in (text, text.title()):
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
    parsed = pd.to_datetime(text, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


def _future_row(
    row: pd.Series,
    columns: tuple[str, str, str, str],
    trade_day: date | None,
) -> tuple[str, date, float] | None:
    inst, symbol_col, expiry_col, oi_col = columns
    kind = str(row[inst]).replace(" ", "").upper()
    if kind not in _FUT_INSTRUMENTS:
        return None
    symbol = _clean_symbol(row[symbol_col])
    expiry = _parse_day(row[expiry_col])
    oi = _to_float(row[oi_col])
    if symbol is None or expiry is None or oi is None:
        return None
    if trade_day is not None and expiry < trade_day:
        return None
    return symbol, expiry, oi


def _future_columns(frame: pd.DataFrame) -> tuple[str, str, str, str] | None:
    found = (
        _find_column(frame, ("INSTRUMENT", "FININSTRMTP")),
        _find_column(frame, _SYMBOL_ALIASES),
        _find_column(frame, ("EXPIRY_DT", "XPRYDT")),
        _find_column(frame, ("OPEN_INT", "OPNINTRST")),
    )
    if any(col is None for col in found):
        return None
    return found  # type: ignore[return-value]


def _oi_by_contract(frame: pd.DataFrame, trade_day: date | None) -> dict[tuple[str, date], float]:
    columns = _future_columns(frame)
    if columns is None:
        return {}
    out: dict[tuple[str, date], float] = {}
    for _, row in frame.iterrows():
        parsed = _future_row(row, columns, trade_day)
        if parsed is not None:
            symbol, expiry, oi = parsed
            out[(symbol, expiry)] = oi
    return out


def _nearest_oi(frame: pd.DataFrame, trade_day: date | None) -> dict[str, tuple[date, float]]:
    best: dict[str, tuple[date, float]] = {}
    for (symbol, expiry), oi in _oi_by_contract(frame, trade_day).items():
        current = best.get(symbol)
        if current is None or expiry < current[0]:
            best[symbol] = (expiry, oi)
    return best


def oi_change_pct_by_symbol(
    today: pd.DataFrame,
    prior: pd.DataFrame,
    trade_date: date | str | None = None,
) -> dict[str, float]:
    """Percent OI change for the nearest open stock future. Missing contracts stay absent."""
    trade_day = trade_date if isinstance(trade_date, date) else _parse_day(trade_date)
    current = _nearest_oi(today, trade_day)
    earlier = _oi_by_contract(prior, trade_day)
    out: dict[str, float] = {}
    for symbol, (expiry, oi_now) in current.items():
        oi_then = earlier.get((symbol, expiry))
        if oi_then is None or oi_then == 0:
            continue
        out[symbol] = round((oi_now - oi_then) / oi_then * 100, 4)
    return out


def _trade_sign(value: object) -> int:
    text = str(value).strip().upper()
    if text in {"BUY", "B"}:
        return 1
    if text in {"SELL", "S"}:
        return -1
    return 0


def net_shares_by_symbol(frame: pd.DataFrame) -> dict[str, float]:
    """Buy quantity minus sell quantity. Symbols with no rows are absent, not zero."""
    if frame.empty:
        return {}
    symbol_col = _find_column(frame, _SYMBOL_ALIASES)
    qty_col = _find_column(frame, ("QUANTITYTRADED", "QUANTITY", "QTY"))
    side_col = _find_column(frame, ("BUY/SELL", "BUYSELL"))
    if symbol_col is None or qty_col is None:
        return {}
    totals: dict[str, float] = {}
    for _, row in frame.iterrows():
        symbol = _clean_symbol(row[symbol_col])
        qty = _to_float(row[qty_col])
        sign = _trade_sign(row[side_col]) if side_col else 1
        if symbol is None or qty is None or sign == 0:
            continue
        totals[symbol] = totals.get(symbol, 0.0) + sign * qty
    return totals


def short_sell_qty_by_symbol(frame: pd.DataFrame) -> dict[str, float]:
    if frame.empty:
        return {}
    symbol_col = _find_column(frame, _SYMBOL_ALIASES)
    qty_col = _find_column(frame, ("QUANTITY", "QTY", "SHORTSELLQTY"))
    if symbol_col is None or qty_col is None:
        return {}
    totals: dict[str, float] = {}
    for _, row in frame.iterrows():
        symbol = _clean_symbol(row[symbol_col])
        qty = _to_float(row[qty_col])
        if symbol is None or qty is None:
            continue
        totals[symbol] = totals.get(symbol, 0.0) + qty
    return totals


def participant_oi_nets(frame: pd.DataFrame) -> dict[str, float]:
    """Market-level long minus short contracts for FII, DII, Pro, and Client."""
    if frame.empty:
        return {}
    name_col = _find_column(frame, ("CLIENTTYPE", "PARTICIPANT"))
    long_col = _find_column(frame, ("TOTALLONGCONTRACTS",))
    short_col = _find_column(frame, ("TOTALSHORTCONTRACTS",))
    if name_col is None or long_col is None or short_col is None:
        return {}
    out: dict[str, float] = {}
    for _, row in frame.iterrows():
        key = _PARTICIPANTS.get(str(row[name_col]).strip().upper())
        long_qty, short_qty = _to_float(row[long_col]), _to_float(row[short_col])
        if key is None or long_qty is None or short_qty is None:
            continue
        out[key] = out.get(key, 0.0) + (long_qty - short_qty)
    return out


def india_vix_summary(frame: pd.DataFrame) -> tuple[float | None, float | None]:
    """(latest close, percent change from the first close to the last)."""
    if frame.empty:
        return None, None
    close_col = _find_column(frame, ("CLOSE_INDEX_VAL", "CLOSE"))
    if close_col is None:
        return None, None
    ordered = _sort_by_day(frame)
    closes = [c for c in (_to_float(v) for v in ordered[close_col].tolist()) if c is not None]
    if not closes:
        return None, None
    if len(closes) < 2 or closes[0] == 0:
        return closes[-1], None
    change = round((closes[-1] - closes[0]) / closes[0] * 100, 4)
    return closes[-1], change


def _sort_by_day(frame: pd.DataFrame) -> pd.DataFrame:
    stamp = _find_column(frame, ("TIMESTAMP", "DATE"))
    if stamp is None:
        return frame
    return frame.assign(_day=frame[stamp].map(_parse_day)).sort_values("_day", na_position="first")


def _labels_by_symbol(frame: pd.DataFrame, label_aliases: tuple[str, ...]) -> dict[str, list[str]]:
    if frame.empty:
        return {}
    symbol_col = _find_column(frame, _SYMBOL_ALIASES)
    label_col = _find_column(frame, label_aliases)
    if symbol_col is None or label_col is None:
        return {}
    out: dict[str, list[str]] = {}
    for _, row in frame.iterrows():
        symbol = _clean_symbol(row[symbol_col])
        label = str(row[label_col]).strip()
        if symbol is None or label.upper() in {"", "NAN", "NONE"}:
            continue
        bucket = out.setdefault(symbol, [])
        if label not in bucket:
            bucket.append(label)
    return out


def corporate_actions_by_symbol(frame: pd.DataFrame) -> dict[str, list[str]]:
    return _labels_by_symbol(frame, ("SUBJECT", "PURPOSE", "PURPOSETEXT"))


def result_filings_by_symbol(frame: pd.DataFrame) -> dict[str, str]:
    """Latest period label per symbol. The last row in the frame wins."""
    labels = _labels_by_symbol(frame, ("PERIOD", "FINANCIALYEAR", "REPORTINGQUARTER"))
    return {symbol: values[-1] for symbol, values in labels.items()}


def fii_dii_nets(frame: pd.DataFrame) -> dict[str, float]:
    """Latest published nets. Keys keep the historical `*_30d` names."""
    fii_total = 0.0
    dii_total = 0.0
    if frame.empty:
        return {"fii_net_30d": fii_total, "dii_net_30d": dii_total}
    category_col = _find_column(frame, ("CATEGORY",))
    value_col = _find_column(frame, ("NETVALUE", "NET"))
    if category_col is None or value_col is None:
        return {"fii_net_30d": fii_total, "dii_net_30d": dii_total}
    for _, row in frame.iterrows():
        category = str(row[category_col]).upper()
        value = _to_float(row[value_col])
        if value is None:
            continue
        if "FII" in category or "FPI" in category:
            fii_total += value
        elif "DII" in category:
            dii_total += value
    return {"fii_net_30d": fii_total, "dii_net_30d": dii_total}


def _as_frame(value: pd.DataFrame | None) -> pd.DataFrame:
    return value if isinstance(value, pd.DataFrame) else pd.DataFrame()


@dataclass
class NseMarketSnapshot:
    """One cached market-wide NSE file set, joined later by symbol."""

    trade_date: str | None = None
    fresh: bool = False
    delivery_pct: dict[str, float] = field(default_factory=dict)
    delivery_qty: dict[str, float] = field(default_factory=dict)
    ban_symbols: list[str] = field(default_factory=list)
    oi_change_pct: dict[str, float] = field(default_factory=dict)
    bulk_net_shares: dict[str, float] = field(default_factory=dict)
    block_net_shares: dict[str, float] = field(default_factory=dict)
    short_sell_qty: dict[str, float] = field(default_factory=dict)
    participant_oi: dict[str, float] = field(default_factory=dict)
    india_vix: float | None = None
    india_vix_change_pct: float | None = None
    corporate_actions: dict[str, list[str]] = field(default_factory=dict)
    result_filings: dict[str, str] = field(default_factory=dict)
    fii_net_30d: float = 0.0
    dii_net_30d: float = 0.0

    @classmethod
    def empty(cls) -> NseMarketSnapshot:
        return cls()

    def available(self) -> bool:
        return bool(
            self.trade_date
            or self.delivery_pct
            or self.ban_symbols
            or self.bulk_net_shares
            or self.block_net_shares
            or self.short_sell_qty
            or self.oi_change_pct
        )

    def symbol_view(self, symbol: str) -> dict[str, Any]:
        actions = self.corporate_actions.get(symbol) or []
        return {
            "delivery_pct": self.delivery_pct.get(symbol),
            "delivery_qty": self.delivery_qty.get(symbol),
            "oi_change_pct": self.oi_change_pct.get(symbol),
            "bulk_net_shares": self.bulk_net_shares.get(symbol),
            "block_net_shares": self.block_net_shares.get(symbol),
            "short_sell_qty": self.short_sell_qty.get(symbol),
            "recent_corporate_action": "; ".join(actions) or None,
            "recent_result": self.result_filings.get(symbol),
        }

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["ban_symbols"] = sorted(self.ban_symbols)
        payload.pop("fresh", None)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NseMarketSnapshot:
        known = {item.name for item in fields(cls)}
        payload = {key: data[key] for key in known if key in data}
        payload["fresh"] = False
        return cls(**payload)


def build_snapshot(
    *,
    trade_date: str | None,
    cash: pd.DataFrame | None = None,
    ban: pd.DataFrame | list[Any] | None = None,
    fo_today: pd.DataFrame | None = None,
    fo_prior: pd.DataFrame | None = None,
    bulk: pd.DataFrame | None = None,
    block: pd.DataFrame | None = None,
    short: pd.DataFrame | None = None,
    participant: pd.DataFrame | None = None,
    vix: pd.DataFrame | None = None,
    actions: pd.DataFrame | None = None,
    filings: pd.DataFrame | None = None,
    flows: pd.DataFrame | None = None,
    fresh: bool = True,
) -> NseMarketSnapshot:
    """Assemble parsed frames into one snapshot. None frames contribute nothing."""
    vix_level, vix_change = india_vix_summary(_as_frame(vix))
    flows_out = fii_dii_nets(_as_frame(flows))
    trade_day = trade_date if isinstance(trade_date, date) else _parse_day(trade_date)
    banned = [] if ban is None else sorted(ban_symbols(ban if isinstance(ban, list) else _as_frame(ban)))
    return NseMarketSnapshot(
        trade_date=None if trade_day is None else trade_day.strftime("%d-%m-%Y"),
        fresh=fresh,
        delivery_pct=delivery_pct_by_symbol(_as_frame(cash)),
        delivery_qty=delivery_qty_by_symbol(_as_frame(cash)),
        ban_symbols=banned,
        oi_change_pct=oi_change_pct_by_symbol(_as_frame(fo_today), _as_frame(fo_prior), trade_day),
        bulk_net_shares=net_shares_by_symbol(_as_frame(bulk)),
        block_net_shares=net_shares_by_symbol(_as_frame(block)),
        short_sell_qty=short_sell_qty_by_symbol(_as_frame(short)),
        participant_oi=participant_oi_nets(_as_frame(participant)),
        india_vix=vix_level,
        india_vix_change_pct=vix_change,
        corporate_actions=corporate_actions_by_symbol(_as_frame(actions)),
        result_filings=result_filings_by_symbol(_as_frame(filings)),
        fii_net_30d=flows_out["fii_net_30d"],
        dii_net_30d=flows_out["dii_net_30d"],
    )
