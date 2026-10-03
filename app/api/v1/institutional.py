"""Institutional scanner preset endpoints (separate from the strategy scan)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends

from app.core.models.institutional import (
    InstitutionalScreenRequest,
    InstitutionalScreenResponse,
    PresetCatalog,
    PresetInfo,
    ScreenCounts,
    ScreenOutcomeModel,
)
from app.engines.institutional_screen import (
    BFSI_WAIVED_GATES,
    COMMON_GATES,
    PRESETS,
    GateConfig,
    ScreenOutcome,
)
from app.services.institutional_screen_runner import ScreenRun

router = APIRouter(prefix="/institutional-screen", tags=["institutional-screen"])

_runner: Any | None = None


def get_institutional_runner() -> Any:
    global _runner
    if _runner is None:
        from app.services.institutional_screen_runner import InstitutionalScreenRunner

        _runner = InstitutionalScreenRunner()
    return _runner


def _preset_info(name: str) -> PresetInfo:
    spec = PRESETS[name]
    gates = [*COMMON_GATES, *spec.extra_gates]
    return PresetInfo(
        name=name,
        description=spec.description,
        gates=gates,
        bfsi_waived_gates=[g for g in gates if g in BFSI_WAIVED_GATES],
        components={c: [m for m, _ in metrics] for c, metrics in spec.components.items()},
        weights=spec.weights,
    )


def _outcome_model(outcome: ScreenOutcome) -> ScreenOutcomeModel:
    return ScreenOutcomeModel(**asdict(outcome), failed_gates=outcome.failed_gates)


def to_response(run: ScreenRun, config: GateConfig) -> InstitutionalScreenResponse:
    eligible = [_outcome_model(o) for o in run.eligible]
    rejected = [_outcome_model(o) for o in run.rejected]
    return InstitutionalScreenResponse(
        preset=run.preset,
        universes=run.universes,
        run_at=run.run_at,
        counts=ScreenCounts(
            screened=len(run.results),
            eligible=len(eligible),
            rejected=len(rejected),
            skipped=len(run.skipped),
        ),
        gate_config=asdict(config),
        eligible=eligible,
        rejected=rejected,
        skipped=run.skipped,
        csv_path=str(run.csv_path) if run.csv_path else None,
    )


@router.get("/presets", response_model=PresetCatalog)
def list_presets() -> PresetCatalog:
    return PresetCatalog(
        presets=[_preset_info(name) for name in PRESETS],
        gate_config=asdict(GateConfig()),
    )


@router.post("", response_model=InstitutionalScreenResponse)
async def run_institutional_screen(
    request: InstitutionalScreenRequest,
    runner: Any = Depends(get_institutional_runner),
) -> InstitutionalScreenResponse:
    config = GateConfig(min_sector_peers=request.min_sector_peers)
    run = await runner.run(
        request.preset, request.universes, config=config, export_csv=request.export_csv
    )
    return to_response(run, config)
