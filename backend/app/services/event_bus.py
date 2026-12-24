"""In-process pub/sub for live investigation progress (SSE).

Single-worker design: subscribers get a bounded queue of JSON-serializable
events. When Redis is configured, events are also published to a channel so
multiple workers can serve SSE (best-effort; local fallback always works).
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict, deque
from typing import Any

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

MAX_QUEUE = 500
MAX_RECENT = 200

_subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
_recent: dict[str, deque] = defaultdict(lambda: deque(maxlen=MAX_RECENT))


def publish(investigation_id: str, event: dict[str, Any]) -> None:
    """Publish an event to all live subscribers (and retain recent history)."""
    _recent[investigation_id].append(event)
    for queue in list(_subscribers.get(investigation_id, ())):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:  # pragma: no cover
            pass
    _redis_publish(investigation_id, event)


def _redis_publish(investigation_id: str, event: dict[str, Any]) -> None:
    if not settings.redis_url:
        return
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1)
        client.publish(f"btm:investigations:{investigation_id}", json.dumps(event, default=str))
    except Exception as exc:  # noqa: BLE001 - telemetry only, never fail the run
        logger.debug("redis_publish_failed: %s", exc)


async def subscribe(investigation_id: str) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue(maxsize=MAX_QUEUE)
    _subscribers[investigation_id].add(queue)
    # Replay recent events so late subscribers see earlier progress.
    for event in list(_recent.get(investigation_id, ())):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:  # pragma: no cover
            break
    return queue


def unsubscribe(investigation_id: str, queue: asyncio.Queue) -> None:
    _subscribers[investigation_id].discard(queue)


def recent_events(investigation_id: str) -> list[dict[str, Any]]:
    return list(_recent.get(investigation_id, ()))
