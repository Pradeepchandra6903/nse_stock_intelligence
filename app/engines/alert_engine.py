"""Evaluate alert rules after a scan completes."""

import logging
from dataclasses import dataclass

from app.core.models.scan import ScanResponse
from app.services.notifiers import send_email, send_telegram

logger = logging.getLogger(__name__)


@dataclass
class AlertResult:
    triggered: list[str]
    message: str


class AlertEngine:
    def evaluate(self, response: ScanResponse) -> AlertResult:
        triggered: list[str] = []
        lines = [
            f"NSE Scan {response.scan_id[:8]}",
            f"Universe: {response.universes} | Strategies: {response.strategies}",
            f"Regime: {response.regime} | Scored: {response.scored_count}",
        ]

        if response.macro:
            lines.append(
                f"Macro risk-on: {response.macro.risk_on_score:.2f} ({response.macro.regime_label})"
            )

        for r in response.ranked[:5]:
            lines.append(
                f"#{r.rank} {r.symbol} score={r.composite_score:.2f} {r.verdict or '-'} "
                f"setup={r.setup_label or '-'}"
            )
            if r.verdict == "BUY" and (r.swing_probability or 0) >= 65:
                triggered.append(f"swing_setup:{r.symbol}")
            if (r.setup_label or "") == "breakout":
                triggered.append(f"breakout:{r.symbol}")

        if response.concentration_warning:
            triggered.append("sector_concentration")
            lines.append(f"WARN: {response.concentration_warning}")

        if response.sector_rotation:
            leaders = [s.sector for s in response.sector_rotation if s.tier == "strongest"][:3]
            if leaders:
                lines.append(f"Sector leaders: {', '.join(leaders)}")

        message = "\n".join(lines)
        return AlertResult(triggered=triggered, message=message)

    async def notify(self, response: ScanResponse, email: bool = False) -> AlertResult:
        result = self.evaluate(response)
        if result.triggered or response.ranked:
            await send_telegram(result.message)
            if email:
                send_email("NSE Stock Intelligence Scan", result.message)
        return result
