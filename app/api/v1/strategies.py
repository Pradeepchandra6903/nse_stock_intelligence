"""Strategy endpoints."""

from fastapi import APIRouter

from app.core.models.scan import StrategyInfo
from app.engines.strategy_weights import ALL_STRATEGIES, STRATEGY_DESCRIPTIONS

router = APIRouter(prefix="/strategies", tags=["strategies"])


@router.get("", response_model=list[StrategyInfo])
def list_strategies() -> list[StrategyInfo]:
    return [
        StrategyInfo(
            key=k,
            name=k.replace("_", " ").title(),
            weights=v,
            description=STRATEGY_DESCRIPTIONS.get(k, ""),
        )
        for k, v in ALL_STRATEGIES.items()
    ]
