from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from typing import Optional

from app.domain.models import InventorySellRoute, InventorySellRoutesResult, MarketItem, SteamInventoryItem, SteamInventoryResult
from app.service.market.collector import collect_items, enrich_with_sell_prices, filter_market_items
from app.service.market.sell_routes import build_sell_route_options


class InventorySellRouteService:
    def build_routes(
        self,
        inventory: SteamInventoryResult,
        *,
        currency: str | None = None,
        market_items: Optional[list[MarketItem]] = None,
        market_source: str = "live",
        max_routes_per_item: int = 5,
    ) -> InventorySellRoutesResult:
        if not inventory.items:
            return InventorySellRoutesResult(
                items=[],
                source=inventory.source,
                notice=inventory.notice,
                last_synced_at=inventory.last_synced_at,
            )

        if market_items is None:
            market_items = collect_items(currency)
            if not market_items:
                return InventorySellRoutesResult(
                    items=[],
                    source="unavailable",
                    notice="No market data fetched",
                )
            market_items = filter_market_items(market_items)
            enrich_with_sell_prices(market_items)
            market_source = "live"

        if not market_items:
            return InventorySellRoutesResult(
                items=[],
                source=market_source if market_source != "live" else "waiting",
                notice="Market data is loading, try again in a moment",
            )

        grouped_market_items: dict[str, list] = defaultdict(list)
        for market_item in market_items:
            grouped_market_items[market_item.name].append(market_item)

        route_items: list[InventorySellRoute] = []
        for inventory_item in inventory.items:
            route_items.append(self._build_item_route(
                inventory_item,
                grouped_market_items.get(inventory_item.market_hash_name, []),
                max_routes=max_routes_per_item,
            ))

        route_items.sort(
            key=lambda item: (
                item.best_route is None,
                -(item.best_route.net_price if item.best_route else 0),
                item.item_name.lower(),
            ),
        )

        return InventorySellRoutesResult(
            items=route_items,
            source=market_source,
            last_synced_at=datetime.now(timezone.utc).isoformat(),
        )

    @staticmethod
    def _build_item_route(
        inventory_item: SteamInventoryItem,
        market_group: list,
        *,
        max_routes: int,
    ) -> InventorySellRoute:
        if not inventory_item.tradable:
            return InventorySellRoute(
                item_key=inventory_item.key,
                item_name=inventory_item.name,
                inventory_quantity=inventory_item.quantity,
                tradable=inventory_item.tradable,
                marketable=inventory_item.marketable,
                notice="Item is not tradable yet",
            )

        routes = build_sell_route_options(market_group)
        limited_routes = [replace(route) for route in routes[:max_routes]]
        return InventorySellRoute(
            item_key=inventory_item.key,
            item_name=inventory_item.name,
            inventory_quantity=inventory_item.quantity,
            tradable=inventory_item.tradable,
            marketable=inventory_item.marketable,
            best_route=replace(routes[0]) if routes else None,
            routes=limited_routes,
            notice=None if routes else "No sell route available",
        )


inventory_sell_route_service = InventorySellRouteService()
