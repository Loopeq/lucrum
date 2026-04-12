from __future__ import annotations

import math
from typing import Dict, List

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import clamp, request, to_float
from app.service.market.sell_params import SellParamsInput, calculate_liquidity_score, calculate_sell_reference_price, calculate_volatility_score


class WhitemarketAdapter:
    name = "Whitemarket"
    sell_fee = settings.whitemarket_sell_fee
    withdraw_fee = settings.whitemarket_withdraw_fee
    MAX_PAGES = settings.whitemarket_max_pages
    PAGE_SIZE = settings.whitemarket_page_size
    EXPORT_URL = "https://s3.white.market/export/v1/prices/730.json"

    def _fetch_reference_prices(self) -> Dict[str, float]:
        query = '''
        query MarketList($search: MarketProductSearchInput, $forwardPagination: ForwardPaginationInput) {
            market_list(search: $search, forwardPagination: $forwardPagination) {
                pageInfo { hasNextPage endCursor }
                edges {
                    node {
                        item {
                            description {
                                name
                                ... on CSGOSteamItem {
                                    isStatTrak
                                    isSouvenir
                                    steamPrice { value currency }
                                }
                            }
                        }
                    }
                }
            }
        }
        '''

        refs: Dict[str, float] = {}
        cursor = None

        for _ in range(self.MAX_PAGES):
            data = request("POST", "https://api.white.market/graphql/api", json={
                "query": query,
                "variables": {
                    "search": {
                        "appId": "CSGO",
                        "distinctValues": True,
                        "isWeaponAndGear": settings.whitemarket_is_weapon_and_gear,
                        "sort": {
                            "field": settings.whitemarket_sort_field,
                            "type": settings.whitemarket_sort_type,
                        },
                    },
                    "forwardPagination": {"after": cursor, "first": self.PAGE_SIZE},
                },
                "operationName": "MarketList",
            })

            ml = data.get("data", {}).get("market_list", {}) if isinstance(data, dict) else {}
            edges = ml.get("edges", []) if isinstance(ml, dict) else []
            if not edges:
                break

            for edge in edges:
                node = edge.get("node", {}) if isinstance(edge, dict) else {}
                item_data = node.get("item", {}) if isinstance(node, dict) else {}
                desc = item_data.get("description", {}) if isinstance(item_data, dict) else {}
                if not isinstance(desc, dict):
                    continue

                name = desc.get("name") or ""
                if not name or name in refs:
                    continue

                if desc.get("isStatTrak") or desc.get("isSouvenir"):
                    continue

                steam_price_raw = desc.get("steamPrice")
                if not isinstance(steam_price_raw, dict):
                    continue

                steam_price = to_float(steam_price_raw.get("value"))
                if not steam_price or steam_price <= 0:
                    continue

                refs[name] = steam_price

            page_info = ml.get("pageInfo", {}) if isinstance(ml, dict) else {}
            cursor = page_info.get("endCursor") if isinstance(page_info, dict) else None
            if not cursor or not page_info.get("hasNextPage"):
                break

        return refs

    def fetch(self) -> List[MarketItem]:
        rows = request("GET", self.EXPORT_URL, timeout=120, retries=1)
        if not isinstance(rows, list):
            rows = rows.get("data", []) if isinstance(rows, dict) else []

        refs = self._fetch_reference_prices()
        items: List[MarketItem] = []

        for row in rows:
            if not isinstance(row, dict):
                continue

            name = row.get("market_hash_name") or ""
            price = to_float(row.get("price"))
            if not name or not price or price <= 0:
                continue

            if name.startswith("StatTrak") or name.startswith("Souvenir "):
                continue

            qty = int(to_float(row.get("market_product_count")) or 1)
            sell_ref = refs.get(name)
            link = row.get("market_product_link") or "https://white.market/"

            sell_params = SellParamsInput(
                suggested_price=sell_ref,
                sales_7d=qty,
                qty=qty,
            )

            items.append(MarketItem(
                market=self.name,
                name=name,
                buy_price=price,
                quantity=max(1, qty),
                link=link,
                buy_fee_pct=0.0,
                sell_fee_pct=self.sell_fee,
                withdraw_fee_pct=self.withdraw_fee,
                liquidity_score=calculate_liquidity_score(sell_params),
                volatility_score=calculate_volatility_score(sell_params),
                sell_reference_price=sell_ref,
                allow_as_sell=bool(sell_ref and sell_ref > 0),
                extra={"qty": qty, "steam_price": sell_ref},
            ))

        return items