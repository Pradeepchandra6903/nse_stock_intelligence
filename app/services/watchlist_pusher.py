"""Push scan results to Fyers watchlist."""

import logging

from app.integrations.fyers_client import FyersClient

logger = logging.getLogger(__name__)


class WatchlistPusher:
    def __init__(self) -> None:
        self.fyers = FyersClient()

    def push(self, symbols: list[str], watchlist_id: str, top_n: int = 10) -> bool:
        syms = symbols[:top_n]
        return self.fyers.add_to_watchlist(watchlist_id, syms)
