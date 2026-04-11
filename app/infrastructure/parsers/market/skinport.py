from __future__ import annotations

import math
from typing import List, Optional
from urllib.parse import quote

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import HTTPError, clamp, request, to_float


class SkinportAdapter:
    name = "Skinport"
    buy_fee = 0.0

    def __init__(self, currency: str = None, sell_fee: Optional[float] = None):
        self.currency = (currency or settings.currency).upper()
        self.sell_fee = sell_fee if sell_fee is not None else settings.skinport_sell_fee

    @staticmethod
    def _is_default_version(version: str | None) -> bool:
        return version in (None, "", "default")

    def _fetch_all_sales_history(self) -> dict[str, dict]:
        data = request("GET", "https://api.skinport.com/v1/sales/history", params={
            "app_id": 730,
            "currency": self.currency,
        }, timeout=120)
        if not isinstance(data, list):
            raise HTTPError(f"Expected list, got {type(data).__name__}")

        history_by_name: dict[str, dict] = {}
        for row in data:
            if not isinstance(row, dict):
                continue
            name = row.get("market_hash_name") or ""
            version = row.get("version")
            if not name or not self._is_default_version(version):
                continue
            history_by_name[name] = row
        return history_by_name

    def _fetch_out_of_stock(self) -> List[dict]:
        data = request("GET", "https://api.skinport.com/v1/sales/out-of-stock", params={
            "app_id": 730,
            "currency": self.currency,
        }, timeout=120)
        if not isinstance(data, list):
            raise HTTPError(f"Expected list, got {type(data).__name__}")
        return data

    @staticmethod
    def _history_block_volume(block: dict | None) -> int:
        if not isinstance(block, dict):
            return 0
        return int(to_float(block.get("volume")) or 0)

    @staticmethod
    def _history_block_median(block: dict | None) -> float | None:
        if not isinstance(block, dict):
            return None
        return to_float(block.get("median")) or to_float(block.get("avg"))

    def fetch(self) -> List[MarketItem]:
        history_by_name = self._fetch_all_sales_history()
        out_of_stock_rows = self._fetch_out_of_stock() if settings.skinport_out_of_stock_enabled else []
        data = request("GET", "https://api.skinport.com/v1/items", params={
            "app_id": 730,
            "currency": self.currency,
            "tradable": 1,
        })
        if not isinstance(data, list):
            raise HTTPError(f"Expected list, got {type(data).__name__}")

        items = []
        seen_names: set[str] = set()
        for row in data:
            min_price = to_float(row.get("min_price"))
            qty = int(row.get("quantity") or 0)
            if not min_price or min_price <= 0 or qty <= 0:
                continue

            name = row.get("market_hash_name") or ""
            if not name:
                continue

            version = row.get("version")
            if not self._is_default_version(version):
                continue
            seen_names.add(name)

            suggested = to_float(row.get("suggested_price"))
            median = to_float(row.get("median_price"))

            history_row = history_by_name.get(name) or {}
            last_7_days = history_row.get("last_7_days") or {}
            last_30_days = history_row.get("last_30_days") or {}
            last_90_days = history_row.get("last_90_days") or {}
            sales_7d = self._history_block_volume(last_7_days)
            sales_30d = self._history_block_volume(last_30_days)
            sales_90d = self._history_block_volume(last_90_days)

            # Prefer recent closed-sales medians for sell-side valuation.
            sell_ref = (
                self._history_block_median(last_7_days)
                or self._history_block_median(last_30_days)
                or self._history_block_median(last_90_days)
                or suggested
                or median
            )

            sell_liquid = (
                sales_7d >= settings.skinport_sell_min_7d_volume
                or sales_30d >= settings.skinport_sell_min_30d_volume
            )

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
                sell_reference_price=sell_ref,
                # Skinport public items API is aggregated by market_hash_name, so it can
                # point to stickered/customized listings. Use it as sell/reference only by default.
                allow_as_buy=settings.skinport_allow_as_buy,
                allow_as_sell=bool(sell_ref and sell_ref > 0 and sell_liquid),
                extra={
                    "min_price": min_price,
                    "suggested_price": suggested,
                    "median_price": median,
                    "qty": qty,
                    "version": version,
                    "skinport_source": "items",
                    "skinport_sales_last_7d": sales_7d,
                    "skinport_sales_last_30d": sales_30d,
                    "skinport_sales_last_90d": sales_90d,
                    "skinport_sell_reference_source": (
                        "history_7d" if self._history_block_median(last_7_days)
                        else "history_30d" if self._history_block_median(last_30_days)
                        else "history_90d" if self._history_block_median(last_90_days)
                        else "suggested_price" if suggested
                        else "median_price" if median
                        else None
                    ),
                },
            ))

        for row in out_of_stock_rows:
            if not isinstance(row, dict):
                continue

            name = row.get("market_hash_name") or ""
            version = row.get("version")
            if not name or name in seen_names or not self._is_default_version(version):
                continue

            suggested = to_float(row.get("suggested_price"))
            avg_sale_price = to_float(row.get("avg_sale_price"))
            sales_90d = int(to_float(row.get("sales_last_90d")) or 0)
            sell_ref = avg_sale_price or suggested
            if not sell_ref or sell_ref <= 0:
                continue

            allow_as_sell = sales_90d >= settings.skinport_out_of_stock_min_90d_sales
            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=0.0,
                quantity=max(1, sales_90d),
                link=f"https://skinport.com/market?search={quote(name)}",
                buy_fee_pct=self.buy_fee,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=0.0,
                liquidity_score=clamp(math.log1p(sales_90d), 0.3, 5.0),
                volatility_score=0.3,
                sell_reference_price=sell_ref,
                allow_as_buy=False,
                allow_as_sell=allow_as_sell,
                extra={
                    "version": version,
                    "skinport_source": "out_of_stock",
                    "suggested_price": suggested,
                    "avg_sale_price": avg_sale_price,
                    "skinport_sales_last_7d": 0,
                    "skinport_sales_last_30d": 0,
                    "skinport_sales_last_90d": sales_90d,
                    "skinport_sell_reference_source": "out_of_stock_avg_sale" if avg_sale_price else "suggested_price",
                },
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
                    for f in ("median", "avg"):
                        p = to_float(block.get(f))
                        if p:
                            prices.append(p)
                if prices:
                    result[name] = prices
        return result
