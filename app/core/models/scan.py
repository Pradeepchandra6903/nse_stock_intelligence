"""Pydantic models for scan API."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    universes: list[str] = Field(
        ...,
        description="Universe codes: A (Nifty100), B (Midcap150), C (Smallcap250), D (Micro)",
        examples=[["B", "C"]],
    )
    strategies: list[str] = Field(
        ...,
        description=(
            "Strategy keys — Core: value, momentum, growth, swing, quality, dividend, contrarian, event. "
            "Extended: low_volatility, alpha_discovery, sector_rotation, ai_quant_hybrid, "
            "long_term_compounders, intraday_momentum, positional_trading, multibagger"
        ),
        examples=[["momentum", "growth"]],
    )
    strategy_blend: dict[str, float] | None = Field(
        default=None,
        description="Custom weights per strategy key; equal blend if null",
    )
    top_n: int = Field(default=15, ge=1, le=100)
    custom_strategy_weights: dict[str, dict[str, float]] | None = None
    sync_limit: int = Field(
        default=150,
        description="Max symbols for synchronous scan; larger scans use POST /v1/scan/async",
    )
    deep_fundamentals: bool = Field(
        default=True,
        description=(
            "Fetch fundamentals from Screener for the whole universe (enables the "
            "fundamental score for mid/small/micro caps). Slower for large "
            "universes (~1.2s/symbol); results are cached for reuse."
        ),
    )


class RankedStock(BaseModel):
    rank: int
    symbol: str
    name: str
    sector: str
    composite_score: float
    fund_score: float
    tech_score: float
    sent_score: float
    momentum_score: float | None = None
    risk_score: float | None = None
    swing_probability: float | None = None
    multibagger_probability: float | None = None
    institutional_score: float | None = None
    smc_score: float | None = None
    verdict: str | None = None
    setup_label: str | None = None
    setup_confidence: float | None = None
    cmp: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None
    market_cap: float | None = None
    pe: float | None = None
    roe: float | None = None
    fcf_yield: float | None = None
    entry_zone: str | None = None
    target_1: float | None = None
    target_2: float | None = None
    stop_loss: float | None = None
    risk_reward: float | None = None
    thesis: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    catalysts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    smc_signals: list[str] = Field(default_factory=list)
    time_exit_rule: str | None = None
    factor_breakdown: dict[str, float] = Field(default_factory=dict)
    delivery_pct: float | None = None
    oi_change_pct: float | None = None
    bulk_net_shares: float | None = None
    block_net_shares: float | None = None
    short_sell_qty: float | None = None
    recent_corporate_action: str | None = None
    recent_result: str | None = None


class SectorHeatmapEntry(BaseModel):
    sector: str
    count: int
    pct: float


class SectorRotationEntry(BaseModel):
    sector: str
    relative_strength: float
    momentum_score: float
    tier: str
    stock_count: int
    avg_return_6m: float


class MacroSnapshot(BaseModel):
    risk_on_score: float
    regime_label: str
    usdinr_change_pct: float | None = None
    crude_change_pct: float | None = None
    vix_change_pct: float | None = None
    india_vix: float | None = None
    participant_oi: dict[str, float] = Field(default_factory=dict)
    fetched_at: str | None = None


class ScanResponse(BaseModel):
    scan_id: str
    created_at: datetime
    universes: list[str]
    strategies: list[str]
    universe_size: int
    processed_count: int
    excluded_count: int
    scored_count: int
    data_incomplete_count: int
    regime: str
    regime_hint: dict[str, str]
    ranked: list[RankedStock]
    sector_heatmap: list[SectorHeatmapEntry]
    sector_rotation: list[SectorRotationEntry] = Field(default_factory=list)
    macro: MacroSnapshot | None = None
    concentration_warning: str | None = None
    export_paths: dict[str, str]
    disclaimer: str
    data_vintage: str


class UniverseInfo(BaseModel):
    code: str
    name: str
    description: str
    stock_count: int


class StrategyInfo(BaseModel):
    key: str
    name: str
    weights: dict[str, float]
    description: str


class JobStatus(BaseModel):
    job_id: str
    status: str
    progress: float | None = None
    result: ScanResponse | None = None
    error: str | None = None


class WatchlistPushRequest(BaseModel):
    scan_id: str
    watchlist_id: str | None = None
    watchlist_name: str = "NSE_Intelligence"
    top_n: int = 10
    confirm: bool = False
