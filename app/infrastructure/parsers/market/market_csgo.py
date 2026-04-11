from __future__ import annotations

import math
from typing import Dict, List
from urllib.parse import quote

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import HTTPError, clamp, request, to_float


class MarketCSGOAdapter:
    name = "Market.CSGO"
    sell_fee = settings.marketcsgo_sell_fee
    withdraw_fee = settings.marketcsgo_withdraw_fee

    def __init__(self, currency: str = "EUR"):
        self.currency = currency.upper()

    def fetch(self) -> List[MarketItem]:
        data = request("GET", f"https://market.csgo.com/api/v2/prices/class_instance/{self.currency}.json")
        if not isinstance(data, dict):
            raise HTTPError(f"Expected dict, got {type(data).__name__}")

        raw_items = data.get("items") or {}
        if not isinstance(raw_items, dict):
            raise HTTPError("Expected items dict")

        # Aggregate by name: each listing is an individual item with stickers/float/etc.
        # We take the minimum price (cheapest listing) and the buy_order from the cheapest listing.
        agg: Dict[str, Dict] = {}
        for row in raw_items.values():
            if not isinstance(row, dict):
                continue
            name = row.get("market_hash_name") or row.get("hash_name") or ""
            price = to_float(row.get("price"))
            if not name or not price or price <= 0:
                continue

            buy_order = to_float(row.get("buy_order")) or 0.0
            avg_price = to_float(row.get("avg_price"))
            popularity = to_float(row.get("popularity_7d")) or 0.0

            if name not in agg:
                agg[name] = {
                    "min_price": price,
                    "avg_price": avg_price,
                    "popularity": popularity,
                    "count": 1,
                    "buy_order_rows": [(price, buy_order)] if buy_order > 0 else [],
                }
            else:
                existing = agg[name]
                existing["count"] += 1
                if price < existing["min_price"]:
                    existing["min_price"] = price
                if popularity > existing["popularity"]:
                    existing["popularity"] = popularity
                if buy_order > 0:
                    existing["buy_order_rows"].append((price, buy_order))
                if avg_price and (not existing.get("avg_price") or existing.get("avg_price") == 0):
                    existing["avg_price"] = avg_price

        items = []
        for name, info in agg.items():
            price = info["min_price"]
            buy_order_rows = info.get("buy_order_rows", [])
            cheap_buy_orders = [buy_order for row_price, buy_order in buy_order_rows if row_price <= price * 2.0 and buy_order > 0]
            avg_price = info.get("avg_price")
            popularity = info["popularity"]
            count = info["count"]
            buy_order_depth = len(cheap_buy_orders)

            # Market.CSGO sell-side is instant sell into user buy orders.
            # If there are no buy orders near the cheapest listing, do not enable sell-side.
            if cheap_buy_orders:
                cheap_buy_orders.sort()
                n = len(cheap_buy_orders)
                sell_ref = cheap_buy_orders[n // 2]  # median
            else:
                sell_ref = None

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=price,
                quantity=max(1, count),
                link=f"https://market.csgo.com/en/?search={quote(name)}",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=clamp(math.log1p(popularity if popularity > 0 else count), 0.3, 5.0),
                volatility_score=0.3,
                sell_reference_price=sell_ref,
                allow_as_sell=bool(sell_ref and sell_ref > 0 and buy_order_depth >= settings.marketcsgo_sell_min_buy_order_lots),
                extra={
                    "buy_order_median": sell_ref,
                    "buy_order_depth": buy_order_depth,
                    "avg_price": avg_price,
                    "popularity": popularity,
                    "count": count,
                },
            ))
        return items
