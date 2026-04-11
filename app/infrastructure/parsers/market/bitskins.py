from __future__ import annotations

from typing import List

from app.domain.models import MarketItem
from app.infrastructure.network.http import HTTPError, clamp, price_ref_sell, request, to_float


class BitskinsAdapter:
    name = "Bitskins"
    sell_fee = 0.05
    withdraw_fee = 0.0

    def __init__(self, sell_fee: float = 0.05):
        self.sell_fee = sell_fee

    def fetch(self) -> List[MarketItem]:
        try:
            data = request("POST", "https://api.bitskins.com/market/search/home/730")
        except Exception:
            return []

        if not isinstance(data, dict):
            return []

        items_list = data.get("list") or []
        if not isinstance(items_list, list):
            return []

        items = []
        for row in items_list:
            if not isinstance(row, dict):
                continue

            name = row.get("name") or ""
            price_cents = to_float(row.get("price"))
            if not name or not price_cents or price_cents <= 0:
                continue

            price = price_cents / 100.0
            suggested_cents = to_float(row.get("suggested_price"))
            suggested = suggested_cents / 100.0 if suggested_cents else None

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=price,
                quantity=1,
                link=f"https://bitskins.com/view/{row.get('id')}" if row.get("id") else "https://bitskins.com/",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=0.5,
                volatility_score=0.3,
                sell_reference_price=price_ref_sell([], suggested),
                extra={"asset_id": row.get("asset_id")},
            ))
        return items
