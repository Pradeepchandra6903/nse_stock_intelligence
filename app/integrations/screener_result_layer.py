"""Next layer: use the standalone Screener page when consolidated tables have no years.

The existing consolidated parse is unchanged when year columns are already present.
"""

from __future__ import annotations

import re
from typing import Any

_PERIOD_COLUMN = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+20\d{2}|\bTTM\b",
    re.IGNORECASE,
)
_FINANCIAL_SECTIONS = ("pnl", "balance_sheet", "cash_flow", "quarterly")


def _has_period_column(records: list[Any]) -> bool:
    for row in records:
        if not isinstance(row, dict):
            continue
        if any(_PERIOD_COLUMN.search(str(key)) for key in row):
            return True
    return False


def needs_standalone_layer(parsed: dict[str, Any]) -> bool:
    """True when a financial section came back as labels with no year columns."""
    present = [parsed.get(name) or [] for name in _FINANCIAL_SECTIONS]
    present = [rows for rows in present if rows]
    if not present:
        return False
    return not any(_has_period_column(rows) for rows in present)


def apply_standalone_layer(
    consolidated: dict[str, Any],
    standalone: dict[str, Any],
) -> dict[str, Any]:
    """Keep the consolidated parse unless it is label-only and standalone is not."""
    if needs_standalone_layer(consolidated) and not needs_standalone_layer(standalone):
        return standalone
    return consolidated
