"""Pydantic models for the institutional scanner presets API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PresetName = Literal["quality_accumulation", "garp", "institutional_accumulation"]
_UNIVERSE_CODES = {"A", "B", "C", "D"}

DISCLAIMER = (
    "Rule-based screen on cached Screener fundamentals and Fyers prices. "
    "Scores are sector-relative percentiles among eligible stocks, not forecasts. "
    "Not investment advice."
)


class InstitutionalScreenRequest(BaseModel):
    preset: PresetName = Field(..., description="Scanner preset to run")
    universes: list[str] = Field(..., min_length=1, description="Universe codes A-D")
    min_sector_peers: int = Field(
        default=5, ge=1, le=50,
        description="Eligible peers needed before sector-relative percentiles are used",
    )
    export_csv: bool = Field(default=True, description="Write the detailed CSV to outputs/")

    @field_validator("universes")
    @classmethod
    def _normalise_universes(cls, codes: list[str]) -> list[str]:
        upper = [c.strip().upper() for c in codes]
        bad = sorted(set(upper) - _UNIVERSE_CODES)
        if bad:
            raise ValueError(f"Unknown universe code(s): {bad}; expected A, B, C or D")
        return upper


class ScreenOutcomeModel(BaseModel):
    symbol: str
    sector: str
    preset: str
    eligible: bool
    rank: int | None
    score: float | None
    scoring_scope: str | None
    components: dict[str, float]
    raw: dict[str, float]
    gates: dict[str, bool]
    failed_gates: list[str]
    waived_gates: list[str]
    missing_fields: list[str]
    data_vintage: str | None


class ScreenCounts(BaseModel):
    screened: int
    eligible: int
    rejected: int
    skipped: int


class InstitutionalScreenResponse(BaseModel):
    preset: str
    universes: list[str]
    run_at: str
    counts: ScreenCounts
    gate_config: dict[str, float | int]
    eligible: list[ScreenOutcomeModel]
    rejected: list[ScreenOutcomeModel]
    skipped: list[dict[str, str]]
    csv_path: str | None
    disclaimer: str = DISCLAIMER


class PresetInfo(BaseModel):
    name: str
    description: str
    gates: list[str]
    bfsi_waived_gates: list[str]
    components: dict[str, list[str]]
    weights: dict[str, float]


class PresetCatalog(BaseModel):
    presets: list[PresetInfo]
    gate_config: dict[str, float | int]
