from __future__ import annotations

import asyncio
from dataclasses import asdict

from fastapi import APIRouter, Query

from app.core.config import settings
from app.infrastructure.cache.market_cache import get_cached_market_items
from app.service.market.collector import collect_items, enrich_with_sell_prices, filter_market_items
from app.service.market.optimizer import build_opportunities, optimize

router = APIRouter(prefix="/api/v1/optimizer", tags=["optimizer"])


@router.get("")
async def get_optimizer(
    budget: float = Query(default=100.0, ge=1.0, le=100000.0),
    min_roi: float | None = Query(default=None, ge=0.0, le=1000.0),
    min_price: float | None = Query(default=None, ge=0.0, le=100000.0),
) -> dict:
    currency = settings.currency

    cached = await get_cached_market_items(currency)

    if cached is not None:
        market_items = cached
    else:
        market_items = await asyncio.to_thread(collect_items, currency)
        if market_items:
            market_items = filter_market_items(market_items)
            enrich_with_sell_prices(market_items)

    if not market_items:
        return {
            "budget": budget,
            "invested": 0,
            "profit": 0,
            "roi_pct": 0,
            "items_count": 0,
            "opportunities_found": 0,
            "lines": [],
            "source": "waiting",
            "notice": "Market data is loading, try again in a moment",
        }

    opportunities = build_opportunities(market_items)

    effective_min_roi = min_roi if min_roi is not None else settings.default_min_roi
    effective_min_price = min_price if min_price is not None else settings.default_min_price

    if effective_min_price > 0:
        opportunities = [o for o in opportunities if o.buy_price >= effective_min_price]

    result = optimize(budget, opportunities, min_roi=effective_min_roi)

    return {
        **asdict(result),
        "opportunities_found": len(opportunities),
        "source": "cache" if cached is not None else "live",
    }