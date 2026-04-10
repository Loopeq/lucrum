from __future__ import annotations

import math
from typing import List, Optional

from app.schemas import MarketItem
from app.client.base import request, HTTPError, to_float, clamp, price_ref_buy, price_ref_sell


class SkinportAdapter:
    name = "Skinport"
    buy_fee = 0.0
    default_sell_fee = 0.08

    def __init__(self, currency: str = "EUR", sell_fee: Optional[float] = None):
        self.currency = currency
        self.sell_fee = sell_fee if sell_fee is not None else self.default_sell_fee

    def fetch(self) -> List[MarketItem]:
        data = request("GET", "https://api.skinport.com/v1/items", params={
            "app_id": 730,
            "currency": self.currency,
            "tradable": 1,
        })
        if not isinstance(data, list):
            raise HTTPError(f"Expected list, got {type(data).__name__}")

        items = []
        for row in data:
            min_price = to_float(row.get("min_price"))
            qty = int(row.get("quantity") or 0)
            if not min_price or min_price <= 0 or qty <= 0:
                continue

            name = row.get("market_hash_name") or ""
            if not name:
                continue

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=min_price,
                quantity=qty,
                link=row.get("item_page") or "https://skinport.com/",
                buy_fee_pct=self.buy_fee,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=0.0,
                liquidity_score=clamp(math.log1p(qty), 0.3, 5.0),
                volatility_score=0.3,
                extra={"min_price": min_price, "qty": qty},
            ))
        return items

    def fetch_sales_history(self, names: List[str]) -> dict[str, list[float]]:
        if not names:
            return {}
        data = request("GET", "https://api.skinport.com/v1/sales/history", params={
            "app_id": 730,
            "currency": self.currency,
            "market_hash_name": ",".join(names),
        })
        result = {}
        if isinstance(data, list):
            for row in data:
                name = row.get("market_hash_name")
                if not name:
                    continue
                prices = []
                for key in ("last_24_hours", "last_7_days", "last_30_days"):
                    block = row.get(key) or {}
                    for f in ("median", "average"):
                        p = to_float(block.get(f))
                        if p:
                            prices.append(p)
                if prices:
                    result[name] = prices
        return result
