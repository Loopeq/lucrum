from __future__ import annotations

import math
from typing import List, Optional

from app.schemas import MarketItem
from app.client.base import request, HTTPError, to_float, clamp, price_ref_sell


class WhitemarketAdapter:
    name = "Whitemarket"
    sell_fee = 0.03
    withdraw_fee = 0.0

    def __init__(self, pages: int = 2, sell_fee: float = 0.03):
        self.pages = pages
        self.sell_fee = sell_fee

    def fetch(self) -> List[MarketItem]:
        query = '''
        query MarketList($search: MarketProductSearchInput, $forwardPagination: ForwardPaginationInput) {
            market_list(search: $search, forwardPagination: $forwardPagination) {
                pageInfo { hasNextPage endCursor }
                edges {
                    node {
                        price { value currency }
                        slug
                        similarQty
                        item {
                            appId
                            description {
                                steamPrice { value currency }
                                name
                                ... on CSGOSteamItem {
                                    isStatTrak isSouvenir
                                }
                            }
                        }
                    }
                }
            }
        }
        '''

        items = []
        cursor = None

        for _ in range(self.pages):
            try:
                data = request("POST", "https://api.white.market/graphql/api", json={
                    "query": query,
                    "variables": {
                        "search": {"sort": {"field": "PRICE_ABS_DIFF", "type": "ASC"}},
                        "forwardPagination": {"after": cursor, "first": 60},
                    },
                    "operationName": "MarketList",
                })
            except Exception:
                break

            edges = []
            if isinstance(data, dict):
                ml = data.get("data", {}).get("market_list", {})
                edges = ml.get("edges", []) if isinstance(ml, dict) else []

            if not edges:
                break

            for edge in edges:
                node = edge.get("node", {}) if isinstance(edge, dict) else {}
                if not isinstance(node, dict):
                    continue

                item_data = node.get("item", {})
                desc = item_data.get("description", {}) if isinstance(item_data, dict) else {}

                name = desc.get("name") or ""
                price_val = node.get("price", {}).get("value") if isinstance(node.get("price"), dict) else None
                price = to_float(price_val)

                if not name or not price or price <= 0:
                    continue

                steam_val = desc.get("steamPrice", {}).get("value") if isinstance(desc.get("steamPrice"), dict) else None
                steam_price = to_float(steam_val)

                qty = int(to_float(node.get("similarQty")) or 1)

                items.append(MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=price,
                    quantity=max(1, qty),
                    link=f"https://white.market/item/{node.get('slug')}" if node.get("slug") else "https://white.market/",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee,
                    withdraw_fee_pct=self.withdraw_fee,
                    liquidity_score=clamp(math.log1p(qty), 0.3, 5.0),
                    volatility_score=0.3,
                    sell_reference_price=price_ref_sell([], steam_price),
                    extra={"qty": qty},
                ))

            page_info = data.get("data", {}).get("market_list", {}).get("pageInfo", {}) if isinstance(data, dict) else {}
            cursor = page_info.get("endCursor") if isinstance(page_info, dict) else None
            if not cursor or not page_info.get("hasNextPage"):
                break

        return items
