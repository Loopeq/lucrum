from __future__ import annotations

import math
import sys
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
        page_count = 0

        for page in range(self.pages):
            params = {"limit": 50, "sort_by": "best_deal", "type": "buy_now"}
            if cursor:
                params["cursor"] = cursor

            try:
                data = request("GET", url, params=params, headers={
                    "Origin": "https://csfloat.com",
                    "Referer": "https://csfloat.com/search",
                }, retries=1)
            except Exception as exc:
                print(f"[CSFloat] Request error on page {page}: {exc}", file=sys.stderr)
                break

            # Handle different response formats
            listings = None
            if isinstance(data, list):
                listings = data
            elif isinstance(data, dict):
                # Try common response structures
                listings = data.get("data") or data.get("listings") or data.get("items")

            if not isinstance(listings, list):
                print(f"[CSFloat] Invalid response format on page {page}: {type(listings).__name__}", file=sys.stderr)
                if isinstance(data, dict):
                    print(f"[CSFloat] Response keys: {list(data.keys())}", file=sys.stderr)
                break

            page_count += 1
            items_on_page = 0

            for row in listings:
                if not isinstance(row, dict):
                    continue

                item = row.get("item", {})
                if not isinstance(item, dict):
                    print(f"[CSFloat] Item is not dict: {type(item).__name__}", file=sys.stderr)
                    continue

                name = item.get("market_hash_name")
                price_cents = to_float(row.get("price"))
                
                if not name:
                    print(f"[CSFloat] Missing market_hash_name in item", file=sys.stderr)
                    continue
                
                if not price_cents or price_cents <= 0:
                    print(f"[CSFloat] Invalid price for {name}: {price_cents}", file=sys.stderr)
                    continue

                price = price_cents / 100.0
                scm = item.get("scm") or {}
                scm_price = to_float(scm.get("price"))
                scm_volume = int(to_float(scm.get("volume")) or 0)

                # Steam Community Market price as reference, adjusted by cash ratio
                sell_ref = None
                if scm_price:
                    sell_ref = (scm_price / 100.0) * self.cash_ratio
                else:
                    print(f"[CSFloat] No SCM price for {name}, using buy price as reference", file=sys.stderr)
                    # Fallback: use buy price as sell reference (conservative approach)
                    sell_ref = price * 1.2  # Assume 20% markup for selling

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
                    extra={"scm_volume": scm_volume, "scm_price": scm_price},
                ))
                items_on_page += 1

            print(f"[CSFloat] Page {page_count}: {items_on_page} items", file=sys.stderr)
            
            cursor = data.get("cursor") if isinstance(data, dict) else None
            if not cursor:
                print(f"[CSFloat] No cursor in response, ending pagination", file=sys.stderr)
                break

        print(f"[CSFloat] Total fetched: {len(items)} items from {page_count} pages", file=sys.stderr)
        return items