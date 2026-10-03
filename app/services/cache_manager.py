"""SQLite metadata + Parquet blob cache with TTL."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import settings


class CacheManager:
    def __init__(self) -> None:
        self.db_path = settings.cache_path / "cache_meta.db"
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS symbol_cache_meta (
                    symbol TEXT NOT NULL,
                    dataset TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    ttl_expires_at TEXT NOT NULL,
                    path TEXT NOT NULL,
                    PRIMARY KEY (symbol, dataset)
                )
                """
            )

    def _parquet_path(self, symbol: str, dataset: str) -> Path:
        return settings.cache_path / dataset / f"{symbol}.parquet"

    def is_fresh(self, symbol: str, dataset: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT ttl_expires_at FROM symbol_cache_meta WHERE symbol=? AND dataset=?",
                (symbol, dataset),
            ).fetchone()
        if not row:
            return False
        expires = datetime.fromisoformat(row[0])
        return datetime.utcnow() < expires

    def fetched_at(self, symbol: str, dataset: str) -> str | None:
        """ISO timestamp of the last successful put, or None when never cached."""
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT fetched_at FROM symbol_cache_meta WHERE symbol=? AND dataset=?",
                (symbol, dataset),
            ).fetchone()
        return row[0] if row else None

    def get(self, symbol: str, dataset: str) -> Any | None:
        if not self.is_fresh(symbol, dataset):
            return None
        return self.get_stale(symbol, dataset)

    def get_stale(self, symbol: str, dataset: str) -> Any | None:
        """Read the cached blob regardless of TTL; None when nothing is on disk."""
        if dataset == "price":
            path = self._parquet_path(symbol, dataset)
            if not path.exists():
                return None
            return pd.read_parquet(path)
        json_path = settings.cache_path / dataset / f"{symbol}.json"
        if not json_path.exists():
            return None
        return json.loads(json_path.read_text())

    def put(
        self,
        symbol: str,
        dataset: str,
        data: Any,
        ttl_hours: int | None = None,
        ttl_days: int | None = None,
    ) -> None:
        now = datetime.utcnow()
        if ttl_days:
            expires = now + timedelta(days=ttl_days)
        else:
            expires = now + timedelta(hours=ttl_hours or 24)

        base = settings.cache_path / dataset
        base.mkdir(parents=True, exist_ok=True)

        if dataset == "price" and isinstance(data, pd.DataFrame):
            path = self._parquet_path(symbol, dataset)
            data.to_parquet(path, index=False)
            meta_path = str(path)
        else:
            path = base / f"{symbol}.json"
            path.write_text(json.dumps(data, default=str))
            meta_path = str(path)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO symbol_cache_meta
                (symbol, dataset, fetched_at, ttl_expires_at, path)
                VALUES (?, ?, ?, ?, ?)
                """,
                (symbol, dataset, now.isoformat(), expires.isoformat(), meta_path),
            )

    def price_ttl(self) -> int:
        return settings.price_ttl_hours

    def fundamentals_ttl(self) -> int:
        return settings.fundamentals_ttl_days
