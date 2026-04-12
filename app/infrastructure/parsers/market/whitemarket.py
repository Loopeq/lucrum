from __future__ import annotations

import math
import sys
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

        for page in range(self.MAX_PAGES):
            try:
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
            except Exception as exc:
                print(f"[Whitemarket] GraphQL request error on page {page}: {exc}", file=sys.stderr)
                break

            if not isinstance(data, dict):
                print(f"[Whitemarket] Invalid response type: {type(data).__name__}", file=sys.stderr)
                break

            # Check for GraphQL errors
            if "errors" in data:
                errors = data.get("errors", [])
                print(f"[Whitemarket] GraphQL errors: {errors}", file=sys.stderr)
                break

            ml = data.get("data", {}).get("market_list", {}) if isinstance(data, dict) else {}
            if not isinstance(ml, dict):
                print(f"[Whitemarket] market_list is not dict: {type(ml).__name__}", file=sys.stderr)
                break

            edges = ml.get("edges", []) if isinstance(ml, dict) else []
            if not edges:
                print(f"[Whitemarket] No edges on page {page}, ending pagination", file=sys.stderr)
                break

            refs_on_page = 0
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
                refs_on_page += 1

            print(f"[Whitemarket] Page {page + 1}: {refs_on_page} reference prices", file=sys.stderr)

            page_info = ml.get("pageInfo", {}) if isinstance(ml, dict) else {}
            cursor = page_info.get("endCursor") if isinstance(page_info, dict) else None
            if not cursor or not page_info.get("hasNextPage"):
                print(f"[Whitemarket] No more pages (cursor={bool(cursor)}, hasNextPage={page_info.get('hasNextPage')})", file=sys.stderr)
                break

        print(f"[Whitemarket] Total reference prices fetched: {len(refs)}", file=sys.stderr)
        return refs

    def fetch(self) -> List[MarketItem]:
        print(f"[Whitemarket] Starting fetch from {self.EXPORT_URL}", file=sys.stderr)
        
        try:
            rows = request("GET", self.EXPORT_URL, timeout=120, retries=1)
        except Exception as exc:
            print(f"[Whitemarket] Error fetching export: {exc}", file=sys.stderr)
            return []

        if not isinstance(rows, list):
            rows_data = rows.get("data", []) if isinstance(rows, dict) else []
            if not isinstance(rows_data, list):
                print(f"[Whitemarket] Invalid export format: {type(rows).__name__}, data type: {type(rows_data).__name__}", file=sys.stderr)
                return []
            rows = rows_data

        print(f"[Whitemarket] Export contains {len(rows)} items", file=sys.stderr)

        print(f"[Whitemarket] Fetching reference prices from GraphQL", file=sys.stderr)
        refs = self._fetch_reference_prices()
        
        items: List[MarketItem] = []
        items_with_ref = 0
        items_without_ref = 0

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

            if not sell_ref:
                items_without_ref += 1
            else:
                items_with_ref += 1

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

        print(f"[Whitemarket] Total items: {len(items)}, with refs: {items_with_ref}, without refs: {items_without_ref}", file=sys.stderr)
        return items