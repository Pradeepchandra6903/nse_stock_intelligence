"""Institutional scanner presets — pure gate + sector-relative ranking logic (no I/O).

Three presets share one conservative safety layer and differ in extra gates and
in how the eligible survivors are ranked:

* ``quality_accumulation`` — sustainable growth, ROE/ROCE, cash conversion,
  low leverage, improving FII+DII ownership.
* ``garp`` — the same quality/growth gates plus sector-relative P/E, P/B and
  PEG valuation.
* ``institutional_accumulation`` — quarterly and 3-year FII+DII increases with
  liquidity, history, quality and float-saturation safeguards.

Every outcome carries the raw values, each gate's verdict, waived gates (BFSI),
missing fields, component scores and the scope (sector or universe) used for
percentiles, so a result is always explainable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean
from typing import Callable

import pandas as pd

from app.utils import percentile_score

PRESET_NAMES: tuple[str, ...] = ("quality_accumulation", "garp", "institutional_accumulation")

BFSI_SECTORS = {"Financial Services", "Banks", "NBFC", "Insurance"}
BFSI_KEYWORDS = ("nbfc", "finance", "financial", "bank", "insurance")
BFSI_WAIVED_GATES = ("debt_to_equity_max", "roce_min", "ocf_positive_3y")

# Fields the Screener public page does not publish; missing means "assume clean"
# but the gap is still reported so the user can see it.
OPTIONAL_PASS_WHEN_MISSING = {"promoter_pledging"}

# Context every preset reports in `raw` even when it does not rank on them,
# so a result row can always be read without opening Screener.
CONTEXT_FIELDS: tuple[str, ...] = (
    "market_cap", "current_price", "pe", "pb", "roe", "roce",
    "sales_growth_3y", "profit_growth_3y", "promoter_holding", "promoter_pledging",
    "institutional_holding", "institutional_holding_change", "institutional_holding_change_3y",
    "delivery_pct", "oi_change_pct", "bulk_net_shares", "block_net_shares", "short_sell_qty",
)

NSE_GATES: tuple[str, ...] = ("delivery_min", "bulk_block_not_net_sell", "short_selling_light")


@dataclass(frozen=True)
class GateConfig:
    """Conservative institutional defaults (user-selected)."""

    min_growth_3y: float = 0.0
    min_roe: float = 15.0
    min_roce: float = 15.0
    max_debt_to_equity: float = 1.5
    max_pledging: float = 10.0
    min_daily_value_inr: float = 1e7
    min_history_days: int = int(252 * 3 * 0.6)
    max_institutional_holding: float = 75.0
    min_sector_peers: int = 5
    min_delivery_pct: float = 30.0
    max_short_to_delivery: float = 0.02


@dataclass(frozen=True)
class StockFacts:
    """Everything the engine needs for one stock; I/O happens upstream."""

    symbol: str
    sector: str
    fundamentals: dict[str, float]
    avg_daily_value: float | None = None
    history_days: int | None = None
    data_vintage: str | None = None
    nse_available: bool = True
    delivery_pct: float | None = None
    delivery_qty: float | None = None
    oi_change_pct: float | None = None
    bulk_net_shares: float | None = None
    block_net_shares: float | None = None
    short_sell_qty: float | None = None


@dataclass
class ScreenOutcome:
    symbol: str
    sector: str
    preset: str
    eligible: bool
    gates: dict[str, bool]
    waived_gates: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    raw: dict[str, float] = field(default_factory=dict)
    components: dict[str, float] = field(default_factory=dict)
    score: float | None = None
    rank: int | None = None
    scoring_scope: str | None = None
    data_vintage: str | None = None

    @property
    def failed_gates(self) -> list[str]:
        return [name for name, ok in self.gates.items() if not ok]


# ---------------------------------------------------------------------------
# Preset definitions
# ---------------------------------------------------------------------------

Metric = tuple[str, bool]  # (field name, lower_is_better)


@dataclass(frozen=True)
class PresetSpec:
    description: str
    extra_gates: tuple[str, ...]
    components: dict[str, tuple[Metric, ...]]
    weights: dict[str, float]


PRESETS: dict[str, PresetSpec] = {
    "quality_accumulation": PresetSpec(
        description=(
            "Sustainable growth, ROE/ROCE >= 15%, positive operating cash flow in each "
            "of the last 3 years, low leverage/pledging and rising FII+DII ownership over 3 years."
        ),
        extra_gates=("ocf_positive_3y", "institutional_3y_rising"),
        components={
            "quality": (("roe", False), ("roce", False), ("roe_5y", False)),
            "growth": (("sales_growth_3y", False), ("profit_growth_3y", False), ("profit_growth_5y", False)),
            "cash_conversion": (("earnings_quality", False), ("fcf_to_pat", False)),
            "leverage": (("debt_to_equity_used", True),),
            "accumulation": (("institutional_holding_change", False), ("institutional_holding_change_3y", False)),
        },
        weights={"quality": 0.30, "growth": 0.25, "cash_conversion": 0.15, "leverage": 0.10, "accumulation": 0.20},
    ),
    "garp": PresetSpec(
        description=(
            "Growth at a reasonable price: the quality/growth gates plus positive P/E and P/B, "
            "ranked on sector-relative P/E, P/B and PEG (P/E over 3-year profit growth)."
        ),
        extra_gates=("valuation_available",),
        components={
            "growth": (("sales_growth_3y", False), ("profit_growth_3y", False), ("profit_growth_ttm", False)),
            "valuation": (("pe", True), ("pb", True), ("peg_calc", True)),
            "quality": (("roe", False), ("roce", False)),
        },
        weights={"growth": 0.35, "valuation": 0.35, "quality": 0.30},
    ),
    "institutional_accumulation": PresetSpec(
        description=(
            "FII+DII holding rising both quarter-on-quarter and over 3 years, with combined "
            "institutional ownership still below 75% so there is room to accumulate."
        ),
        extra_gates=("institutional_qoq_rising", "institutional_3y_rising", "institutional_not_saturated"),
        components={
            "accumulation": (
                ("institutional_holding_change", False),
                ("institutional_holding_change_3y", False),
                ("fii_holding_change", False),
                ("dii_holding_change", False),
            ),
            "quality": (("roe", False), ("roce", False)),
            "growth": (("profit_growth_3y", False), ("sales_growth_3y", False)),
        },
        weights={"accumulation": 0.50, "quality": 0.25, "growth": 0.25},
    ),
}

COMMON_GATES: tuple[str, ...] = (
    "sales_growth_3y_positive",
    "profit_growth_3y_positive",
    "roe_min",
    "roce_min",
    "debt_to_equity_max",
    "pledging_max",
    "liquidity_min",
    "history_min",
    *NSE_GATES,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def is_bfsi(sector: str) -> bool:
    if sector in BFSI_SECTORS:
        return True
    return any(keyword in sector.lower() for keyword in BFSI_KEYWORDS)


def _valid(value: float | int | None) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


_FACT_FIELDS = (
    "avg_daily_value", "history_days", "delivery_pct", "delivery_qty",
    "oi_change_pct", "bulk_net_shares", "block_net_shares", "short_sell_qty",
)


def _get(facts: StockFacts, key: str) -> float | None:
    if key in _FACT_FIELDS:
        value = getattr(facts, key, None)
    else:
        value = facts.fundamentals.get(key)
    return float(value) if _valid(value) else None


def debt_to_equity_used(facts: StockFacts) -> float | None:
    """Explicit Screener D/E when present, else the balance-sheet derived figure."""
    explicit = _get(facts, "debt_to_equity")
    return explicit if explicit is not None else _get(facts, "debt_to_equity_calc")


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------

GateFn = Callable[[StockFacts, GateConfig], tuple[bool, list[str]]]


def _threshold_gate(
    key: str, predicate: Callable[[float, GateConfig], bool], *, pass_when_missing: bool = False
) -> GateFn:
    def gate(facts: StockFacts, cfg: GateConfig) -> tuple[bool, list[str]]:
        value = _get(facts, key)
        if value is None:
            return pass_when_missing, [key]
        return predicate(value, cfg), []

    return gate


def _de_gate(facts: StockFacts, cfg: GateConfig) -> tuple[bool, list[str]]:
    value = debt_to_equity_used(facts)
    if value is None:
        return False, ["debt_to_equity"]
    return value <= cfg.max_debt_to_equity, []


def _valuation_gate(facts: StockFacts, cfg: GateConfig) -> tuple[bool, list[str]]:
    pe, pb = _get(facts, "pe"), _get(facts, "pb")
    missing = [k for k, v in (("pe", pe), ("pb", pb)) if v is None]
    if missing:
        return False, missing
    return pe > 0 and pb > 0, []


def _bulk_not_sell(facts: StockFacts) -> bool:
    if facts.bulk_net_shares is None and facts.block_net_shares is None:
        return True
    return (facts.bulk_net_shares or 0.0) + (facts.block_net_shares or 0.0) >= 0


def _short_gate(facts: StockFacts, cfg: GateConfig) -> tuple[bool, list[str]]:
    qty = facts.short_sell_qty
    if qty is None or qty <= 0:
        return True, []
    if facts.delivery_qty is None or facts.delivery_qty <= 0:
        return True, ["delivery_qty"]
    return qty / facts.delivery_qty <= cfg.max_short_to_delivery, []


GATE_FUNCTIONS: dict[str, GateFn] = {
    "sales_growth_3y_positive": _threshold_gate("sales_growth_3y", lambda v, c: v > c.min_growth_3y),
    "profit_growth_3y_positive": _threshold_gate("profit_growth_3y", lambda v, c: v > c.min_growth_3y),
    "roe_min": _threshold_gate("roe", lambda v, c: v >= c.min_roe),
    "roce_min": _threshold_gate("roce", lambda v, c: v >= c.min_roce),
    "debt_to_equity_max": _de_gate,
    "pledging_max": _threshold_gate(
        "promoter_pledging", lambda v, c: v <= c.max_pledging, pass_when_missing=True
    ),
    "liquidity_min": _threshold_gate("avg_daily_value", lambda v, c: v >= c.min_daily_value_inr),
    "history_min": _threshold_gate("history_days", lambda v, c: v >= c.min_history_days),
    "valuation_available": _valuation_gate,
    "ocf_positive_3y": _threshold_gate("ocf_negative_years", lambda v, c: v == 0),
    "institutional_qoq_rising": _threshold_gate("institutional_holding_change", lambda v, c: v > 0),
    "institutional_3y_rising": _threshold_gate("institutional_holding_change_3y", lambda v, c: v > 0),
    "institutional_not_saturated": _threshold_gate(
        "institutional_holding", lambda v, c: v <= c.max_institutional_holding
    ),
    "delivery_min": lambda facts, cfg: (
        (facts.delivery_pct is not None and facts.delivery_pct >= cfg.min_delivery_pct),
        [],
    ),
    "bulk_block_not_net_sell": lambda facts, cfg: (_bulk_not_sell(facts), []),
    "short_selling_light": _short_gate,
}


def _nse_waiver(name: str, facts: StockFacts) -> str | None:
    if name not in NSE_GATES:
        return None
    if not facts.nse_available:
        return name
    if name == "delivery_min" and facts.delivery_pct is None:
        return "delivery_pct"
    return None


def _preset_spec(preset: str) -> PresetSpec:
    if preset not in PRESETS:
        raise ValueError(f"Unknown preset '{preset}'. Choose one of {PRESET_NAMES}.")
    return PRESETS[preset]


def evaluate_gates(
    preset: str, facts: StockFacts, cfg: GateConfig
) -> tuple[dict[str, bool], list[str], list[str]]:
    """Return (gate verdicts, waived gate names, missing field names) for one stock."""
    spec = _preset_spec(preset)
    bfsi = is_bfsi(facts.sector)
    gates: dict[str, bool] = {}
    waived: list[str] = []
    missing: list[str] = []
    for name in (*COMMON_GATES, *spec.extra_gates):
        if bfsi and name in BFSI_WAIVED_GATES:
            waived.append(name)
            continue
        waiver = _nse_waiver(name, facts)
        if waiver is not None:
            waived.append(name)
            if waiver not in missing:
                missing.append(waiver)
            continue
        passed, gaps = GATE_FUNCTIONS[name](facts, cfg)
        gates[name] = passed
        missing.extend(g for g in gaps if g not in missing)
    return gates, waived, missing


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def _raw_metrics(facts: StockFacts, spec: PresetSpec) -> dict[str, float]:
    """Collect every value the preset ranks on, plus derived PEG and the D/E used."""
    ranked_keys = [key for metrics in spec.components.values() for key, _ in metrics]
    raw: dict[str, float] = {}
    for key in (*CONTEXT_FIELDS, *ranked_keys):
        value = _get(facts, key)
        if value is not None:
            raw[key] = value
    de = debt_to_equity_used(facts)
    if de is not None:
        raw["debt_to_equity_used"] = de
    pe, growth = _get(facts, "pe"), _get(facts, "profit_growth_3y")
    if pe is not None and growth is not None and pe > 0 and growth > 0:
        raw["peg_calc"] = pe / growth
    return raw


def _metric_frame(outcomes: list[ScreenOutcome]) -> pd.DataFrame:
    rows = [{"symbol": o.symbol, "sector": o.sector, **o.raw} for o in outcomes]
    return pd.DataFrame(rows)


def _peer_frame(frame: pd.DataFrame, sector: str, cfg: GateConfig) -> tuple[pd.DataFrame, str]:
    peers = frame[frame["sector"] == sector]
    if len(peers) >= cfg.min_sector_peers:
        return peers, "sector"
    return frame, "universe"


def _metric_score(peers: pd.DataFrame, key: str, inverse: bool, value: float | None) -> float:
    if value is None or key not in peers.columns:
        return 50.0
    score = percentile_score(peers[key], value, inverse=inverse)
    return 50.0 if math.isnan(score) else score


def _score_outcome(outcome: ScreenOutcome, spec: PresetSpec, peers: pd.DataFrame) -> None:
    components: dict[str, float] = {}
    for name, metrics in spec.components.items():
        scores = []
        for key, inverse in metrics:
            value = outcome.raw.get(key)
            if value is None and key not in outcome.missing_fields:
                outcome.missing_fields.append(key)
            scores.append(_metric_score(peers, key, inverse, value))
        components[name] = round(mean(scores), 2)
    outcome.components = components
    outcome.score = round(sum(components[n] * w for n, w in spec.weights.items()), 2)


def _rank(eligible: list[ScreenOutcome]) -> None:
    eligible.sort(key=lambda o: (-(o.score or 0.0), o.symbol))
    for position, outcome in enumerate(eligible, start=1):
        outcome.rank = position


def _build_outcome(preset: str, spec: PresetSpec, facts: StockFacts, cfg: GateConfig) -> ScreenOutcome:
    gates, waived, missing = evaluate_gates(preset, facts, cfg)
    return ScreenOutcome(
        symbol=facts.symbol,
        sector=facts.sector,
        preset=preset,
        eligible=all(gates.values()),
        gates=gates,
        waived_gates=waived,
        missing_fields=missing,
        raw=_raw_metrics(facts, spec),
        data_vintage=facts.data_vintage,
    )


def run_preset(
    preset: str, stocks: list[StockFacts], config: GateConfig | None = None
) -> list[ScreenOutcome]:
    """Gate every stock, rank the survivors sector-relatively, return eligible first."""
    cfg = config or GateConfig()
    spec = _preset_spec(preset)
    outcomes = [_build_outcome(preset, spec, facts, cfg) for facts in stocks]
    eligible = [o for o in outcomes if o.eligible]
    rejected = [o for o in outcomes if not o.eligible]
    if eligible:
        frame = _metric_frame(eligible)
        for outcome in eligible:
            peers, outcome.scoring_scope = _peer_frame(frame, outcome.sector, cfg)
            _score_outcome(outcome, spec, peers)
        _rank(eligible)
    return [*eligible, *rejected]
