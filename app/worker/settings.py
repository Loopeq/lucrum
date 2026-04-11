from __future__ import annotations

import asyncio
import logging

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings

logger = logging.getLogger(__name__)


async def fetch_market_data(ctx: dict) -> int:
    from app.infrastructure.cache.market_refresh import refresh_market_cache

    loop = asyncio.get_running_loop()
    count = await loop.run_in_executor(None, refresh_market_cache, settings.currency)
    logger.info("fetch_market_data: %d items cached", count)
    return count


async def startup(ctx: dict) -> None:
    logger.info("worker started (redis=%s)", settings.redis_url)


async def shutdown(ctx: dict) -> None:
    logger.info("worker stopped")


def _parse_redis_settings() -> RedisSettings:
    from urllib.parse import urlparse

    parsed = urlparse(settings.redis_url)
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        database=int(parsed.path.lstrip("/")) if parsed.path and parsed.path != "/" else 0,
        password=parsed.password,
    )


_FETCH_INTERVAL_MIN = max(1, settings.worker_market_fetch_interval_sec // 60)
_FETCH_MINUTES = sorted(set(m % 60 for m in range(0, 60, _FETCH_INTERVAL_MIN)))


class WorkerSettings:
    redis_settings = _parse_redis_settings()
    on_startup = startup
    on_shutdown = shutdown
    functions = [fetch_market_data]
    cron_jobs = [
        cron(
            fetch_market_data,
            minute=_FETCH_MINUTES,
            second=0,
            run_at_startup=True,
            unique=True,
            keep_result=0,
            max_tries=3,
        ),
    ]