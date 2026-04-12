from __future__ import annotations

import math
from typing import Dict, List
from urllib.parse import quote

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import clamp, request, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


class WaxpeerAdapter:
    name = "Waxpeer"
    sell_fee = settings.waxpeer_sell_fee
    withdraw_fee = settings.waxpeer_withdraw_fee
    price_divisor = settings.waxpeer_price_divisor

    def __init__(self, currency: str = None):
        self.currency = (currency or settings.currency).upper()

    def fetch(self) -> List[MarketItem]:
        headers = {}
        api_key = settings.waxpeer_api_key
        if api_key:
            headers["Authorization"] = api_key

        data = request("GET", "https://api.waxpeer.com/v1/prices/snapshot", params={"game": "csgo"}, headers=headers)

        rows = data
        if isinstance(data, dict):
            for key in ("data", "items", "result"):
                if key in data:
                    rows = data[key]
                    break

        if not isinstance(rows, list):
            rows = list(rows.values()) if isinstance(rows, dict) else []

        agg: Dict[str, Dict] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = row.get("market_hash_name") or row.get("name") or ""
            price = to_float(row.get("min")) or to_float(row.get("min_price")) or to_float(row.get("price"))
            steam_price = to_float(row.get("steam_price") or row.get("steamPrice") or row.get("suggested_price"))
            if not name or not price or price <= 0:
                continue
            price = price / self.price_divisor
            if steam_price and steam_price > self.price_divisor:
                steam_price = steam_price / self.price_divisor

            if name not in agg or price < agg[name]["min_price"]:
                agg[name] = {
                    "min_price": price,
                    "steam_price": steam_price or agg.get(name, {}).get("steam_price"),
                    "count": agg.get(name, {}).get("count", 0) + 1,
                }
            else:
                agg[name]["count"] += 1
                if steam_price and not agg[name].get("steam_price"):
                    agg[name]["steam_price"] = steam_price

        items = []
        for name, info in agg.items():
            price = info["min_price"]
            count = info["count"]
            steam_price = info.get("steam_price")

            sell_params = SellParamsInput(
                suggested_price=steam_price,
                sales_7d=count,
                qty=count,
            )
            sell_ref = calculate_sell_reference_price(sell_params)

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=price,
                quantity=max(1, count),
                link=f"https://waxpeer.com/?search={quote(name)}",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=calculate_liquidity_score(sell_params),
                volatility_score=calculate_volatility_score(sell_params),
                sell_reference_price=sell_ref,
                allow_as_sell=bool(steam_price and steam_price > 0),
                extra={"count": count, "steam_price": steam_price},
            ))
        return items