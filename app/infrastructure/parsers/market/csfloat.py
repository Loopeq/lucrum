from __future__ import annotations

import math
from typing import List
from urllib.parse import quote

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import clamp, request, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


class CSFloatAdapter:
    name = "CSFloat"
    sell_fee = settings.csfloat_sell_fee
    withdraw_fee = settings.csfloat_withdraw_fee

    def __init__(self, pages: int = None):
        self.pages = pages or settings.csfloat_pages
        self.cash_ratio = settings.steam_cash_ratio

    def fetch(self) -> List[MarketItem]:
        url = "https://csfloat.com/api/v1/listings"
        items = []
        cursor = None

        for _ in range(self.pages):
            params = {"limit": 50, "sort_by": "best_deal", "type": "buy_now"}
            if cursor:
                params["cursor"] = cursor

            try:
                data = request("GET", url, params=params, headers={
                    "Origin": "https://csfloat.com",
                    "Referer": "https://csfloat.com/search",
                }, retries=1)
            except Exception:
                break

            listings = data if isinstance(data, list) else data.get("data") if isinstance(data, dict) else None
            if not isinstance(listings, list):
                break

            for row in listings:
                item = row.get("item", {})
                if not isinstance(item, dict):
                    continue

                name = item.get("market_hash_name")
                price_cents = to_float(row.get("price"))
                if not name or not price_cents or price_cents <= 0:
                    continue

                price = price_cents / 100.0
                scm = item.get("scm") or {}
                scm_price = to_float(scm.get("price"))
                scm_volume = int(to_float(scm.get("volume")) or 0)

                # Steam Community Market price as reference, adjusted by cash ratio
                sell_ref = None
                if scm_price:
                    sell_ref = (scm_price / 100.0) * self.cash_ratio

                sell_params = SellParamsInput(
                    suggested_price=sell_ref,
                    sales_7d=scm_volume if scm_volume > 0 else 1,
                    qty=1,
                )

                items.append(MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=price,
                    quantity=1,
                    link=f"https://csfloat.com/item/{row.get('id')}" if row.get("id") else "https://csfloat.com/",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee,
                    withdraw_fee_pct=self.withdraw_fee,
                    liquidity_score=calculate_liquidity_score(sell_params),
                    volatility_score=calculate_volatility_score(sell_params),
                    sell_reference_price=sell_ref,
                    allow_as_sell=bool(sell_ref and sell_ref > 0),
                    extra={"scm_volume": scm_volume},
                ))

            cursor = data.get("cursor") if isinstance(data, dict) else None
            if not cursor:
                break

        return items