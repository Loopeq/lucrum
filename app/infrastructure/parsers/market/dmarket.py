from __future__ import annotations

import os
from typing import Dict, List
from urllib.parse import quote

from app.domain.models import MarketItem
from app.infrastructure.network.http import clamp, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


class DMarketAdapter:
    name = "DMarket"
    sell_fee = 0.02
    withdraw_fee = 0.02

    def __init__(self):
        self.api_key = os.getenv("DMARKET_API_KEY", "").strip()
        self.secret = os.getenv("DMARKET_API_SECRET", "").strip()
        self.base = "https://api.dmarket.com"

    def enabled(self) -> bool:
        return bool(self.api_key and self.secret)

    def _sign_headers(self, method: str, path_with_query: str, body: str = "") -> Dict[str, str]:
        import time

        ts = str(int(time.time()))
        try:
            from nacl.signing import SigningKey
        except Exception as exc:
            raise RuntimeError("DMarket signing requires pynacl: pip install pynacl") from exc
        secret_bytes = bytes.fromhex(self.secret)
        signing_key = SigningKey(secret_bytes)
        payload = method.upper() + path_with_query + body + ts
        signature = signing_key.sign(payload.encode("utf-8")).signature.hex()
        return {
            "X-Api-Key": self.api_key,
            "X-Sign-Date": ts,
            "X-Request-Sign": "dmar ed25519 " + signature,
        }

    def fetch(self, limit: int = 100) -> List[MarketItem]:
        if not self.enabled():
            return []

        from app.infrastructure.network.http import request

        path = "/exchange/v1/market/items"
        params = {
            "gameId": "a8db",
            "currency": "USD",
            "limit": min(limit, 100),
            "orderDir": "asc",
            "title": "",
        }

        from urllib.parse import urlencode
        query = urlencode(params, doseq=True)
        path_with_query = path + ("?" + query if query else "")
        headers = self._sign_headers("GET", path_with_query)

        try:
            data = request("GET", self.base + path, params=params, headers=headers, timeout=35, retries=1)
        except Exception:
            return []

        objects = []
        if isinstance(data, dict):
            objects = data.get("objects") or data.get("items") or data.get("results") or []
        if not isinstance(objects, list):
            return []

        items = []
        for row in objects:
            if not isinstance(row, dict):
                continue

            title = row.get("title") or row.get("marketHashName") or row.get("itemTitle") or ""
            price = to_float(row.get("price"))
            if price is None:
                best_offer = row.get("price", {}) if isinstance(row.get("price"), dict) else {}
                price = to_float(best_offer.get("USD"))
            if not title or not price or price <= 0:
                continue
            if price > 10000:
                price = price / 100.0

            qty = int(to_float(row.get("amount") or row.get("quantity")) or 1)
            suggested = to_float(row.get("suggestedPrice") or row.get("recommendedPrice") or row.get("price"))
            item_id = row.get("itemId") or row.get("item_id") or ""

            sell_params = SellParamsInput(
                suggested_price=suggested,
                sales_7d=qty,
                qty=qty,
            )

            items.append(MarketItem(
                market=self.name,
                name=title,
                buy_price=price,
                quantity=max(1, qty),
                link=f"https://dmarket.com/ingame-items/item-list/csgo-skins?userOfferId={quote(str(item_id))}" if item_id else "https://dmarket.com/",
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=calculate_liquidity_score(sell_params),
                volatility_score=calculate_volatility_score(sell_params),
                sell_reference_price=suggested,
                extra={"qty": qty},
            ))
        return items