from __future__ import annotations

import json
import logging

import redis as redis_sync

from app.core.config import settings
from app.domain.models import MarketItem
from app.service.market.collector import collect_items, enrich_with_sell_prices, filter_market_items

logger = logging.getLogger(__name__)

CACHE_KEY_PREFIX = "lucrum:market"


def _cache_key(currency: str) -> str:
    return f"{CACHE_KEY_PREFIX}:{currency}"


def refresh_market_cache(currency: str | None = None) -> int:
    currency = currency or settings.currency

    try:
        items = collect_items(currency)
    except Exception as exc:
        logger.error("collect_items failed: %s", exc)
        return 0

    if not items:
        logger.warning("collect_items returned 0 items for currency=%s", currency)
        return 0

    items = filter_market_items(items)
    enrich_with_sell_prices(items)

    payload = json.dumps(
        [item.__dict__ for item in items],
        ensure_ascii=False,
    )

    try:
        r = redis_sync.Redis.from_url(settings.redis_url, decode_responses=True)
        r.set(_cache_key(currency), payload, ex=settings.market_cache_ttl_sec)
        r.close()
    except Exception as exc:
        logger.error("redis write failed: %s", exc)
        return len(items)

    logger.info("refreshed market cache: %d items (currency=%s, ttl=%ds)", len(items), currency, settings.market_cache_ttl_sec)
    return len(items)