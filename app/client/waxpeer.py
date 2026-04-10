from __future__ import annotations

import math
import os
from typing import List, Optional

from app.schemas import MarketItem
from app.client.base import request, HTTPError, to_float, clamp


class WaxpeerAdapter:
    name = "Waxpeer"
    sell_fee = 0.05
    withdraw_fee = 0.0

    def __init__(self, currency: str = "USD", sell_fee: Optional[float] = None):
        self.currency = currency.upper()
        self.sell_fee = sell_fee if sell_fee is not None else self.sell_fee
        self.api_key = os.getenv("WAXPEER_API_KEY", "").strip()

    def fetch(self) -> List[MarketItem]:
        headers = {}
        if self.api_key:
            headers["Authorization"] = self.api_key

        data = request("GET", "https://api.waxpeer.com/v1/prices/snapshot", params={"game": "csgo"}, headers=headers)

        rows = data
        if isinstance(data, dict):
            for key in ("data", "items", "result"):
                if key in data:
                    rows = data[key]
                    break

        if not isinstance(rows, list):
            rows = list(rows.values()) if isinstance(rows, dict) else []

        items = []
        for row in rows:
            if not isinstance(row, dict):
                continue

            name = row.get("market_hash_name") or row.get("name") or ""
            min_price = to_float(row.get("min")) or to_float(row.get("min_price")) or to_float(row.get("price"))
            count = int(to_float(row.get("count")) or 1)

            if not name or not min_price or min_price <= 0:
                continue

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=min_price,
                quantity=max(1, count),
                link=f"https://waxpeer.com/market?search={name}",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=clamp(math.log1p(count), 0.3, 5.0),
                volatility_score=0.3,
                extra={"count": count},
            ))
        return items
