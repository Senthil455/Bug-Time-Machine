"""Cache abstraction: Redis when configured, in-process fallback otherwise.

Kept intentionally small — a get/set/delete TTL cache with a decorator.
"""

from __future__ import annotations

import functools
import hashlib
import json
import threading
import time
from collections.abc import Callable
from typing import Any

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

_redis_client: Any = None
_redis_checked = False
_local_store: dict[str, tuple[float, str]] = {}
_local_lock = threading.Lock()


def _get_redis() -> Any | None:
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    if settings.redis_url:
        try:
            import redis  # lazy import; redis is optional at runtime

            _redis_client = redis.Redis.from_url(
                settings.redis_url, decode_responses=True, socket_connect_timeout=2
            )
            _redis_client.ping()
            logger.info("redis_cache_connected", extra={"event": "redis_connected"})
        except Exception as exc:  # noqa: BLE001 - degrade to local cache
            logger.warning("redis_unavailable_falling_back: %s", exc)
            _redis_client = None
    return _redis_client


def cache_get(key: str) -> Any | None:
    client = _get_redis()
    if client is not None:
        raw = client.get(key)
        return json.loads(raw) if raw is not None else None
    now = time.monotonic()
    with _local_lock:
        entry = _local_store.get(key)
        if entry is None:
            return None
        expires_at, raw = entry
        if now > expires_at:
            _local_store.pop(key, None)
            return None
        return json.loads(raw)


def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> None:
    raw = json.dumps(value, default=str)
    client = _get_redis()
    if client is not None:
        client.set(key, raw, ex=ttl_seconds)
        return
    with _local_lock:
        _local_store[key] = (time.monotonic() + ttl_seconds, raw)


def cache_delete(prefix: str) -> None:
    client = _get_redis()
    if client is not None:
        for key in client.scan_iter(match=f"{prefix}*"):
            client.delete(key)
        return
    with _local_lock:
        for key in [k for k in _local_store if k.startswith(prefix)]:
            _local_store.pop(key, None)


def cached(ttl_seconds: int = 300, key_prefix: str = "fn") -> Callable:
    """Decorator caching JSON-serializable results by function name + args."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Skip `self` in cache keys for bound methods.
            key_args = args
            if args and fn.__qualname__.startswith(type(args[0]).__name__ + "."):
                key_args = args[1:]
            blob = json.dumps(
                {"f": fn.__qualname__, "a": key_args, "k": kwargs},
                sort_keys=True,
                default=str,
            )
            key = f"{key_prefix}:{hashlib.sha256(blob.encode()).hexdigest()}"
            hit = cache_get(key)
            if hit is not None:
                return hit
            result = fn(*args, **kwargs)
            if result is not None:
                cache_set(key, result, ttl_seconds)
            return result

        return wrapper

    return decorator
