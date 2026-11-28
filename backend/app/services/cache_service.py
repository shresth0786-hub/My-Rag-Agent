"""
Query-result cache: Redis when REDIS_URL is configured, otherwise a
process-local in-memory TTL dict. Same interface either way so the query
pipeline never breaks when Redis is down.
"""

import hashlib
import json
import time

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

_mem_store: dict[str, tuple[float, str]] = {}
_redis_client = None


def _get_redis():
    global _redis_client
    settings = get_settings()
    if not settings.REDIS_URL:
        return None
    if _redis_client is not None:
        return _redis_client
    try:
        import redis.asyncio as aioredis

        _redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        return _redis_client
    except Exception as exc:  # pragma: no cover
        logger.warning("Redis unavailable, falling back to memory cache: %s", exc)
        return None


def cache_key(query: str, top_k: int, collection: str | None, owner: str | None) -> str:
    raw = f"{query.strip().lower()}|{top_k}|{collection or ''}|{owner or ''}"
    return "qcache:" + hashlib.sha256(raw.encode()).hexdigest()


async def cache_get(key: str) -> dict | None:
    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return None
    client = _get_redis()
    try:
        if client is not None:
            raw = await client.get(key)
            return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("Redis GET failed, trying memory: %s", exc)
    # memory fallback
    item = _mem_store.get(key)
    if not item:
        return None
    expires, raw = item
    if expires < time.time():
        _mem_store.pop(key, None)
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


async def cache_set(key: str, value: dict) -> None:
    from app.services.app_metrics import app_metrics

    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return
    raw = json.dumps(value, ensure_ascii=False)
    client = _get_redis()
    try:
        if client is not None:
            await client.setex(key, settings.QUERY_CACHE_TTL_SECONDS, raw)
            return
    except Exception as exc:
        logger.warning("Redis SET failed, using memory: %s", exc)
    _mem_store[key] = (time.time() + settings.QUERY_CACHE_TTL_SECONDS, raw)
    # bound memory usage
    if len(_mem_store) > 1000:
        oldest = min(_mem_store, key=lambda k: _mem_store[k][0])
        _mem_store.pop(oldest, None)
