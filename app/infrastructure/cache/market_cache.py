from __future__ import annotations

import json
import logging
from typing import Optional

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.cache.redis_client import get_redis

logger = logging.getLogger(__name__)

CACHE_KEY_PREFIX = "lucrum:market"


def _cache_key(currency: str) -> str:
    return f"{CACHE_KEY_PREFIX}:{currency}"


async def get_cached_market_items(currency: str) -> Optional[list[MarketItem]]:
    try:
        redis = get_redis()
    except RuntimeError:
        return None

    try:
        raw = await redis.get(_cache_key(currency))
    except Exception as exc:
        logger.debug("redis read failed: %s", exc)
        return None

    if raw is None:
        return None

    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None

    if not isinstance(payload, list):
        return None

    items = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        try:
            items.append(MarketItem(**entry))
        except TypeError:
            continue

    return items if items else None


async def set_cached_market_items(currency: str, items: list[MarketItem]) -> None:
    try:
        redis = get_redis()
    except RuntimeError:
        return

    payload = json.dumps(
        [item.__dict__ for item in items],
        ensure_ascii=False,
    )

    try:
        await redis.set(_cache_key(currency), payload, ex=settings.market_cache_ttl_sec)
    except Exception as exc:
        logger.debug("redis write failed: %s", exc)