from __future__ import annotations

import math
from typing import List

from app.domain.models import MarketItem
from app.infrastructure.network.http import clamp, request, to_float


class SteamAdapter:
    name = "Steam"
    sell_fee = 0.15

    def __init__(self, currency: str = "EUR", cash_ratio: float = 0.72):
        self.currency = currency.upper()
        self.cash_ratio = cash_ratio
        self.currency_code = {"USD": 1, "EUR": 3, "GBP": 2, "RUB": 5}.get(self.currency, 3)

    def fetch(self, names: List[str]) -> List[MarketItem]:
        items = []
        for name in names:
            try:
                data = request("GET", "https://steamcommunity.com/market/priceoverview/", params={
                    "appid": 730,
                    "market_hash_name": name,
                    "currency": self.currency_code,
                })
                if not isinstance(data, dict) or not data.get("success"):
                    continue

                raw_lowest = data.get("lowest_price")
                raw_median = data.get("median_price")
                raw_volume = data.get("volume", "0")

                lowest = _parse_steam_price(raw_lowest)
                median = _parse_steam_price(raw_median)
                volume = int(str(raw_volume).replace(",", "").replace(".", "")) if raw_volume else 1

                price = median or lowest
                if not price or price <= 0:
                    continue

                items.append(MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=price,
                    quantity=max(1, volume),
                    link=f"https://steamcommunity.com/market/listings/730/{name}",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee,
                    withdraw_fee_pct=(1.0 - self.cash_ratio),
                    liquidity_score=clamp(math.log1p(volume), 0.3, 5.0),
                    volatility_score=0.3,
                    sell_reference_price=price,
                    allow_as_buy=False,
                    allow_as_sell=True,
                    extra={"lowest": lowest, "median": median, "volume": volume},
                ))
            except Exception:
                continue
        return items


def _parse_steam_price(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    allowed = set("0123456789,.-")
    cleaned = "".join(ch for ch in s if ch in allowed)
    if cleaned.count(",") == 1 and cleaned.count(".") == 0:
        cleaned = cleaned.replace(",", ".")
    elif cleaned.count(",") > 0 and cleaned.count(".") > 0:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None
