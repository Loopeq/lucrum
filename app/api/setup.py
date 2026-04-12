from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.infrastructure.cache.redis_client import close_redis, init_redis
from app.infrastructure.database.engine import init_db
from app.infrastructure.network.proxy import proxy_manager, setup_proxies

logger = logging.getLogger(__name__)


def get_cors_origins() -> list[str]:
    return [origin.strip() for origin in settings.api_cors_origins.split(",") if origin.strip()]


def setup_cors(app: FastAPI) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await init_db()
    logger.info("database initialized")

    await setup_proxies()

    try:
        redis = await init_redis()
        app.state.redis = redis
        logger.info("redis connected %s", settings.redis_url)
    except Exception as exc:
        logger.warning("redis init failed: %s — caching disabled", exc)

    app.state.started_at = datetime.now(timezone.utc).isoformat()
    yield

    await close_redis()