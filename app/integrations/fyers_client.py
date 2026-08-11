"""Fyers API v3 wrapper for market data and watchlists."""

import base64
import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import settings
from app.core.exceptions import FyersAuthError
from app.utils import from_fyers_symbol, to_fyers_symbol

logger = logging.getLogger(__name__)

TOKEN_FILE = "fyers_token.json"

# Fyers data APIs are limited to ~10 req/s and ~200 req/min. A shared,
# thread-safe pacer keeps the burst of history requests (run in a thread
# pool) under those limits regardless of how many FyersClient instances exist.
_MIN_REQUEST_INTERVAL = 0.4
_RATE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


def _throttle() -> None:
    global _LAST_REQUEST_AT
    with _RATE_LOCK:
        elapsed = time.monotonic() - _LAST_REQUEST_AT
        if elapsed < _MIN_REQUEST_INTERVAL:
            time.sleep(_MIN_REQUEST_INTERVAL - elapsed)
        _LAST_REQUEST_AT = time.monotonic()


def _is_rate_limit_message(message: str | None) -> bool:
    msg = (message or "").lower()
    return "limit" in msg or "too many" in msg


class FyersClient:
    def __init__(self) -> None:
        self._fyers: Any = None
        self._token_path = settings.cache_path / TOKEN_FILE

    def _load_token(self) -> str | None:
        token = settings.fyers_access_token
        if token:
            return token
        if self._token_path.exists():
            data = json.loads(self._token_path.read_text())
            return data.get("access_token")
        return None

    @staticmethod
    def _token_expiry(token: str) -> datetime | None:
        """Decode the JWT payload and return the expiry as a UTC datetime."""
        try:
            payload_b64 = token.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(payload_b64))
            exp = payload.get("exp")
            if exp is None:
                return None
            return datetime.fromtimestamp(int(exp), tz=timezone.utc)
        except Exception:
            return None

    def token_status(self) -> tuple[str, str]:
        """Return ('ok'|'expired'|'missing', human-readable detail)."""
        token = self._load_token()
        if not token:
            return "missing", (
                "No Fyers access token. Run scripts/fyers_login.py or set "
                "FYERS_ACCESS_TOKEN in .env"
            )
        expiry = self._token_expiry(token)
        if expiry is None:
            return "ok", "Token present (expiry could not be decoded)"
        if expiry <= datetime.now(timezone.utc):
            return "expired", (
                f"Fyers access token expired at {expiry.isoformat()}. "
                "Re-run scripts/fyers_login.py to refresh it"
            )
        return "ok", f"Token valid until {expiry.isoformat()}"

    def save_token(self, access_token: str) -> None:
        self._token_path.write_text(json.dumps({"access_token": access_token}))
        settings.fyers_access_token = access_token

    def connect(self) -> Any:
        if self._fyers is not None:
            return self._fyers

        token = self._load_token()
        if not token:
            raise FyersAuthError(
                "No Fyers access token. Run scripts/fyers_login.py or set FYERS_ACCESS_TOKEN in .env"
            )

        try:
            from fyers_apiv3 import fyersModel

            log_path = settings.cache_path / "fyers_logs"
            log_path.mkdir(parents=True, exist_ok=True)
            self._fyers = fyersModel.FyersModel(
                client_id=settings.fyers_app_id,
                token=token,
                log_path=str(log_path),
            )
            return self._fyers
        except Exception as e:
            raise FyersAuthError(f"Fyers connection failed: {e}") from e

    def _history_request(self, fyers: Any, payload: dict, symbol: str, retries: int = 3) -> dict:
        """Single history call with pacing and exponential backoff on rate limits."""
        backoff = 2.0
        for attempt in range(retries + 1):
            _throttle()
            resp = fyers.history(data=payload)
            if resp.get("s") == "ok":
                return resp
            if _is_rate_limit_message(resp.get("message")) and attempt < retries:
                time.sleep(backoff)
                backoff *= 2
                continue
            return resp
        return resp

    def get_history(
        self,
        symbol: str,
        resolution: str = "D",
        days: int = 730,
    ) -> pd.DataFrame:
        """Fetch OHLCV history; returns empty DataFrame on failure.

        Fyers limits daily/weekly/monthly resolution to 365 days per request,
        so longer ranges are fetched in chunks and concatenated.
        """
        status, detail = self.token_status()
        if status != "ok":
            logger.warning("Fyers history skipped for %s: %s", symbol, detail)
            return pd.DataFrame()

        fyers = self.connect()
        fyers_sym = to_fyers_symbol(symbol)
        max_chunk = 365 if resolution in ("D", "1D", "1W", "1M", "W", "M") else 90

        end = datetime.now()
        start = end - timedelta(days=days)
        all_candles: list = []

        try:
            chunk_end = end
            while chunk_end > start:
                chunk_start = max(start, chunk_end - timedelta(days=max_chunk))
                payload = {
                    "symbol": fyers_sym,
                    "resolution": resolution,
                    "date_format": "1",
                    "range_from": chunk_start.strftime("%Y-%m-%d"),
                    "range_to": chunk_end.strftime("%Y-%m-%d"),
                    "cont_flag": "1",
                }
                resp = self._history_request(fyers, payload, symbol)
                if resp.get("s") != "ok":
                    logger.warning("Fyers history failed for %s: %s", symbol, resp.get("message"))
                    break

                candles = resp.get("candles", [])
                if candles:
                    all_candles.extend(candles)
                chunk_end = chunk_start - timedelta(days=1)

            if not all_candles:
                return pd.DataFrame()

            df = pd.DataFrame(
                all_candles,
                columns=["timestamp", "open", "high", "low", "close", "volume"],
            )
            df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
            df["date"] = pd.to_datetime(df["timestamp"], unit="s")
            df["symbol"] = from_fyers_symbol(fyers_sym)
            return df
        except Exception as e:
            logger.warning("Fyers history error %s: %s", symbol, e)
            return pd.DataFrame()

    def get_quotes(self, symbols: list[str]) -> dict[str, dict]:
        """Batch quotes for symbols (Fyers allows up to 50 symbols per call)."""
        status, detail = self.token_status()
        if status != "ok":
            logger.warning("Fyers quotes skipped: %s", detail)
            return {}

        fyers = self.connect()
        out: dict[str, dict] = {}
        for i in range(0, len(symbols), 50):
            batch = symbols[i : i + 50]
            fyers_syms = ",".join(to_fyers_symbol(s) for s in batch)
            try:
                _throttle()
                resp = fyers.quotes(data={"symbols": fyers_syms})
                if resp.get("s") != "ok":
                    logger.warning("Fyers quotes failed: %s", resp.get("message"))
                    continue
                for q in resp.get("d", []):
                    v = q.get("v", {})
                    sym = from_fyers_symbol(q.get("n", ""))
                    out[sym] = {
                        "ltp": v.get("lp"),
                        "high_52w": v.get("high_price"),
                        "low_52w": v.get("low_price"),
                        "volume": v.get("volume"),
                        "change_pct": v.get("chp"),
                    }
            except Exception as e:
                logger.warning("Fyers quotes error: %s", e)
        return out

    def add_to_watchlist(self, watchlist_id: str, symbols: list[str]) -> bool:
        fyers = self.connect()
        try:
            resp = fyers.update_watchlist(
                data={
                    "id": watchlist_id,
                    "symbols": ",".join(to_fyers_symbol(s) for s in symbols),
                }
            )
            return resp.get("s") == "ok"
        except Exception as e:
            logger.error("Watchlist push failed: %s", e)
            return False
