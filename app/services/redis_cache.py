"""Redis cache layer for scan results and market data."""

import json
import logging
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


class RedisCache:
    def __init__(self) -> None:
        self._client = None

    def connect(self):
        try:
            import redis

            client = redis.from_url(settings.redis_url, decode_responses=True)
            client.ping()
            self._client = client
            return self._client
        except Exception as e:
            self._client = None
            logger.warning("Redis unavailable: %s", e)
            return None

    def get(self, key: str) -> Any | None:
        if not self._client and not self.connect():
            return None
        try:
            val = self._client.get(key)
            return json.loads(val) if val else None
        except Exception as e:
            logger.warning("Redis get failed: %s", e)
            self._client = None
            return None

    def set(self, key: str, value: Any, ttl_seconds: int = 3600) -> bool:
        if not self._client and not self.connect():
            return False
        try:
            self._client.setex(key, ttl_seconds, json.dumps(value, default=str))
            return True
        except Exception as e:
            logger.warning("Redis set failed: %s", e)
            self._client = None
            return False
