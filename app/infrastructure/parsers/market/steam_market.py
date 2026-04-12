from __future__ import annotations

from typing import List

from app.domain.models import MarketItem
from app.infrastructure.network.http import request, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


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

                sell_ref = price * self.cash_ratio if price else None

                sell_params = SellParamsInput(
                    median_7d=median,
                    suggested_price=sell_ref,
                    max_7d=lowest,
                    min_7d=lowest,
                    sales_7d=volume,
                    qty=max(1, volume),
                )

                items.append(MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=price,
                    quantity=max(1, volume),
                    link=f"https://steamcommunity.com/market/listings/730/{name}",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee,
                    withdraw_fee_pct=(1.0 - self.cash_ratio),
                    liquidity_score=calculate_liquidity_score(sell_params),
                    volatility_score=calculate_volatility_score(sell_params),
                    sell_reference_price=sell_ref,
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