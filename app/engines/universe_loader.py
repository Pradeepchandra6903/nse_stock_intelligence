"""Load NSE index universe constituents from bundled CSV files."""

from dataclasses import dataclass

import pandas as pd

from app.config import settings
from app.core.exceptions import UniverseLoadError
from app.engines.strategy_weights import UNIVERSES
from app.utils import to_fyers_symbol


@dataclass
class StockMeta:
    symbol: str
    fyers_symbol: str
    name: str
    sector: str
    universe_codes: list[str]


class UniverseLoader:
    def load(self, universe_codes: list[str]) -> list[StockMeta]:
        if not universe_codes:
            raise UniverseLoadError("No universe codes provided")

        seen: dict[str, StockMeta] = {}
        for code in universe_codes:
            code = code.upper()
            meta = UNIVERSES.get(code)
            if not meta:
                raise UniverseLoadError(f"Unknown universe code: {code}")

            path = settings.indices_path / meta["file"]
            if not path.exists():
                raise UniverseLoadError(f"Index file missing: {path}")

            df = pd.read_csv(path)
            required = {"symbol", "name", "sector"}
            if not required.issubset(df.columns):
                raise UniverseLoadError(f"Invalid CSV columns in {path}")

            for _, row in df.iterrows():
                sym = str(row["symbol"]).strip().upper()
                if sym in seen:
                    if code not in seen[sym].universe_codes:
                        seen[sym].universe_codes.append(code)
                else:
                    seen[sym] = StockMeta(
                        symbol=sym,
                        fyers_symbol=to_fyers_symbol(sym),
                        name=str(row["name"]),
                        sector=str(row["sector"]),
                        universe_codes=[code],
                    )

        return list(seen.values())

    def universe_info(self) -> list[dict]:
        result = []
        for code, meta in UNIVERSES.items():
            path = settings.indices_path / meta["file"]
            count = 0
            if path.exists():
                count = len(pd.read_csv(path))
            result.append(
                {
                    "code": code,
                    "name": meta["name"],
                    "description": meta["description"],
                    "stock_count": count,
                }
            )
        return result
