from __future__ import annotations

import asyncio
from dataclasses import asdict

from fastapi import APIRouter, Query

from app.core.config import settings
from app.infrastructure.cache.market_cache import get_cached_market_items
from app.service.market.collector import collect_items, enrich_with_sell_prices, filter_market_items
from app.service.market.optimizer import build_opportunities, optimize

MARKET_NAMES = sorted([
    "CSFloat",
    "DMarket",
    "Market.CSGO",
    "Skinport",
    "Steam",
    "Waxpeer",
    "Whitemarket",
])

router = APIRouter(prefix="/api/v1/optimizer", tags=["optimizer"])


@router.get("/markets")
async def get_markets() -> dict:
    return {"markets": MARKET_NAMES}


@router.get("")
async def get_optimizer(
    budget: float = Query(default=100.0, ge=1.0, le=100000.0),
    min_roi: float | None = Query(default=None, ge=0.0, le=1000.0),
    max_roi: float | None = Query(default=None, ge=0.0, le=1000.0),
    min_price: float | None = Query(default=None, ge=0.0, le=100000.0),
    max_price: float | None = Query(default=None, ge=0.0, le=100000.0),
    min_qty: int | None = Query(default=None, ge=1, le=10000),
    max_qty: int | None = Query(default=None, ge=1, le=10000),
    buy_markets: str | None = Query(default=None),
    sell_markets: str | None = Query(default=None),
) -> dict:
    currency = settings.currency

    buy_market_set = set(buy_markets.split(",")) if buy_markets else None
    sell_market_set = set(sell_markets.split(",")) if sell_markets else None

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

    if buy_market_set or sell_market_set:
        market_items = [
            item for item in market_items
            if (not buy_market_set or item.market in buy_market_set)
            or (not sell_market_set or item.market in sell_market_set)
        ]

    opportunities = build_opportunities(
        market_items,
        buy_market_set=buy_market_set,
        sell_market_set=sell_market_set,
    )

    effective_min_roi = min_roi if min_roi is not None else 0.0
    if effective_min_roi == 0.0:
        effective_min_roi = 0.0

    if min_price is not None and min_price > 0:
        opportunities = [o for o in opportunities if o.buy_price >= min_price]
    if max_price is not None and max_price > 0:
        opportunities = [o for o in opportunities if o.buy_price <= max_price]
    if max_roi is not None:
        opportunities = [o for o in opportunities if o.raw_roi_pct <= max_roi]

    result = optimize(budget, opportunities, min_roi=effective_min_roi)

    lines = result.lines
    if min_qty is not None:
        lines = [line for line in lines if line["quantity"] >= min_qty]
    if max_qty is not None:
        lines = [line for line in lines if line["quantity"] <= max_qty]

    invested = sum(line["unit_cost"] * line["quantity"] for line in lines)
    profit = sum(line["unit_profit"] * line["quantity"] for line in lines)

    return {
        "budget": round(budget, 2),
        "invested": round(invested, 2),
        "profit": round(profit, 2),
        "roi_pct": round((profit / invested * 100) if invested > 0 else 0, 2),
        "items_count": len(lines),
        "opportunities_found": len(opportunities),
        "lines": lines,
        "source": "cache" if cached is not None else "live",
    }