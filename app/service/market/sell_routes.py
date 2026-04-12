from __future__ import annotations

from typing import Iterable, List, Sequence

from app.core.config import settings
from app.domain.models import MarketItem, SellRouteOption
from app.infrastructure.network.http import median


def is_sell_liquid(item: MarketItem) -> bool:
    if item.market == "Skinport":
        sold_7d = int(item.extra.get("skinport_sales_last_7d") or 0)
        sold_30d = int(item.extra.get("skinport_sales_last_30d") or 0)
        sold_90d = int(item.extra.get("skinport_sales_last_90d") or 0)
        if item.extra.get("skinport_source") == "out_of_stock":
            return sold_90d >= settings.skinport_out_of_stock_min_90d_sales
        return sold_7d >= settings.skinport_sell_min_7d_volume or sold_30d >= settings.skinport_sell_min_30d_volume

    if item.market == "Market.CSGO":
        buy_order_depth = int(item.extra.get("buy_order_depth") or 0)
        popularity = float(item.extra.get("popularity") or 0)
        listing_count = int(item.extra.get("count") or item.quantity or 0)
        return buy_order_depth >= settings.marketcsgo_sell_min_buy_order_lots and (
            popularity >= settings.marketcsgo_sell_min_popularity_7d or listing_count >= settings.sell_min_quantity
        )

    return item.quantity >= settings.sell_min_quantity and item.liquidity_score > 0


def sell_quantity_cap(item: MarketItem) -> int:
    if item.market == "Market.CSGO":
        return max(1, int(item.extra.get("buy_order_depth") or 0))
    return max(1, item.quantity)


def calculate_group_fair_value(group: Sequence[MarketItem]) -> float | None:
    reference_values = [item.buy_price for item in group if item.buy_price > 0 and item.allow_as_buy]
    if not reference_values:
        reference_values = [
            item.sell_reference_price
            for item in group
            if item.sell_reference_price and item.sell_reference_price > 0
        ]
    return median(reference_values) if reference_values else None


def _extract_sales_7d(item: MarketItem) -> int:
    for key in ("skinport_sales_last_7d", "scm_volume", "count", "qty"):
        val = item.extra.get(key)
        if val is not None:
            try:
                return max(0, int(val))
            except (TypeError, ValueError):
                continue
    return 0


def build_sell_route_options(
    group: Sequence[MarketItem],
    *,
    excluded_markets: Iterable[str] | None = None,
    allowed_markets: set | None = None,
) -> List[SellRouteOption]:
    excluded = set(excluded_markets or [])
    fair_value = calculate_group_fair_value(group)
    routes: List[SellRouteOption] = []

    for item in group:
        if item.market in excluded:
            continue
        if allowed_markets and item.market not in allowed_markets:
            continue
        if not item.allow_as_sell or not is_sell_liquid(item):
            continue
        if not item.sell_reference_price or item.sell_reference_price <= 0:
            continue

        gross_price = item.sell_reference_price
        if fair_value and fair_value > 0:
            gross_price = min(gross_price, fair_value * 1.5)

        net_price = gross_price * (1 - item.sell_fee_pct - item.withdraw_fee_pct)
        if net_price <= 0:
            continue

        routes.append(SellRouteOption(
            market=item.market,
            link=item.link,
            gross_price=gross_price,
            net_price=net_price,
            sell_fee_pct=item.sell_fee_pct,
            withdraw_fee_pct=item.withdraw_fee_pct,
            liquidity_score=item.liquidity_score,
            volatility_score=item.volatility_score,
            quantity_cap=sell_quantity_cap(item),
            sales_7d=_extract_sales_7d(item),
        ))

    return sorted(
        routes,
        key=lambda route: (route.net_price, route.liquidity_score, route.quantity_cap),
        reverse=True,
    )
