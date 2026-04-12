from __future__ import annotations

import math
from typing import Dict, List
from urllib.parse import quote

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import HTTPError, clamp, request, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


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

            # Market.CSGO sell-side is instant sell into buy orders.
            # Use buy order median as sell reference, avg_price as 30d median approximation.
            cheap_buy_orders.sort()
            n = len(cheap_buy_orders)
            buy_order_median = cheap_buy_orders[n // 2] if n > 0 else None

            sell_params = SellParamsInput(
                median_7d=buy_order_median,
                median_30d=avg_price,
                suggested_price=avg_price,
                max_7d=cheap_buy_orders[-1] if cheap_buy_orders else None,
                min_7d=cheap_buy_orders[0] if cheap_buy_orders else None,
                sales_7d=int(popularity) if popularity > 0 else count,
                qty=count,
            )
            sell_ref = calculate_sell_reference_price(sell_params)
            vol = calculate_volatility_score(sell_params)

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=price,
                quantity=max(1, count),
                link=f"https://market.csgo.com/en/?search={quote(name)}",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=calculate_liquidity_score(sell_params),
                volatility_score=vol,
                sell_reference_price=sell_ref,
                allow_as_sell=bool(sell_ref and sell_ref > 0 and buy_order_depth >= settings.marketcsgo_sell_min_buy_order_lots),
                extra={
                    "buy_order_median": buy_order_median,
                    "buy_order_depth": buy_order_depth,
                    "avg_price": avg_price,
                    "popularity": popularity,
                    "count": count,
                },
            ))
        return items