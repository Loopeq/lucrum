from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from typing import Dict, List

from app.schemas import MarketItem, Opportunity, Result
from app.settings import settings
from app.client import (
    SkinportAdapter,
    MarketCSGOAdapter,
    WaxpeerAdapter,
    CSFloatAdapter,
    DMarketAdapter,
    WhitemarketAdapter,
    median,
    setup_proxies,
)


def collect_items(currency: str = None) -> List[MarketItem]:
    currency = currency or settings.currency
    items: List[MarketItem] = []

    adapters = [
        (WaxpeerAdapter, lambda: WaxpeerAdapter().fetch()),
        (WhitemarketAdapter, lambda: WhitemarketAdapter().fetch()),
    ]

    if settings.skinport_enabled:
        adapters.insert(0, (SkinportAdapter, lambda: SkinportAdapter(currency=currency).fetch()))

    if settings.marketcsgo_enabled:
        adapters.append((MarketCSGOAdapter, lambda: MarketCSGOAdapter(currency=currency).fetch()))

    if settings.csfloat_enabled:
        adapters.append((CSFloatAdapter, lambda: CSFloatAdapter().fetch()))

    for adapter, fetch in adapters:
        try:
            fetched = fetch()
            items.extend(fetched)
            print(f"[{adapter.__name__}] fetched {len(fetched)} items", file=sys.stderr)
        except Exception as e:
            print(f"[{adapter.__name__}] error: {e}", file=sys.stderr)

    try:
        dm = DMarketAdapter()
        if dm.enabled():
            fetched = dm.fetch()
            items.extend(fetched)
            print(f"[DMarketAdapter] fetched {len(fetched)} items", file=sys.stderr)
    except Exception as e:
        print(f"[DMarketAdapter] error: {e}", file=sys.stderr)

    return items


def enrich_with_sell_prices(items: List[MarketItem]) -> None:
    """Fill sell_reference_price from cross-market median data."""
    by_name: Dict[str, List[MarketItem]] = defaultdict(list)
    for item in items:
        by_name[item.name].append(item)

    for name, group in by_name.items():
        sell_refs = [i.sell_reference_price for i in group if i.sell_reference_price and i.sell_reference_price > 0]
        if not sell_refs:
            continue
        ref = median(sell_refs)
        if not ref:
            continue
        for item in group:
            if not item.sell_reference_price:
                item.sell_reference_price = ref


def is_sell_liquid(item: MarketItem) -> bool:
    if item.market == "Skinport":
        sold_7d = int(item.extra.get("skinport_sales_last_7d") or 0)
        sold_30d = int(item.extra.get("skinport_sales_last_30d") or 0)
        sold_90d = int(item.extra.get("skinport_sales_last_90d") or 0)
        if item.extra.get("skinport_source") == "out_of_stock":
            return sold_90d >= settings.skinport_out_of_stock_min_90d_sales
        return (
            sold_7d >= settings.skinport_sell_min_7d_volume
            or sold_30d >= settings.skinport_sell_min_30d_volume
        )
    if item.market == "Market.CSGO":
        buy_order_depth = int(item.extra.get("buy_order_depth") or 0)
        popularity = float(item.extra.get("popularity") or 0)
        listing_count = int(item.extra.get("count") or item.quantity or 0)
        return (
            buy_order_depth >= settings.marketcsgo_sell_min_buy_order_lots
            and (
                popularity >= settings.marketcsgo_sell_min_popularity_7d
                or listing_count >= settings.sell_min_quantity
            )
        )
    return item.quantity >= settings.sell_min_quantity and item.liquidity_score > 0


def sell_quantity_cap(item: MarketItem) -> int:
    if item.market == "Market.CSGO":
        return max(1, int(item.extra.get("buy_order_depth") or 0))
    return max(1, item.quantity)


def build_opportunities(items: List[MarketItem]) -> List[Opportunity]:
    by_name: Dict[str, List[MarketItem]] = defaultdict(list)
    for item in items:
        by_name[item.name].append(item)

    opportunities = []

    for name, group in by_name.items():
        buy_candidates = [i for i in group if i.buy_price > 0 and i.allow_as_buy]
        if not buy_candidates:
            continue
        buy_item = min(buy_candidates, key=lambda x: x.buy_price)

        sell_candidates = [
            i for i in group
            if i.market != buy_item.market
            and i.allow_as_sell
            and is_sell_liquid(i)
            and i.sell_reference_price
            and i.sell_reference_price > 0
        ]
        if not sell_candidates:
            continue

        # Cross-market price consensus for spoof protection
        all_buy_prices = [i.buy_price for i in group if i.buy_price > 0 and i.allow_as_buy]
        fair_value = median(all_buy_prices)
        if not fair_value or fair_value <= 0:
            continue

        if buy_item.buy_price < fair_value * 0.30:
            continue

        def net_sell(i: MarketItem) -> float:
            return i.sell_reference_price * (1 - i.sell_fee_pct - i.withdraw_fee_pct)

        best_sell = max(sell_candidates, key=net_sell)
        sell_net = net_sell(best_sell)

        # Cap sell net at 1.5x fair value (spike protection)
        sell_net = min(sell_net, fair_value * 1.5)

        buy_cost = buy_item.buy_price * (1 + buy_item.buy_fee_pct)
        profit = sell_net - buy_cost
        roi = (profit / buy_cost) * 100 if buy_cost > 0 else 0

        if roi <= 0:
            continue

        opportunities.append(Opportunity(
            buy_market=buy_item.market,
            sell_market=best_sell.market,
            name=name,
            buy_link=buy_item.link,
            sell_link=best_sell.link,
            buy_price=buy_cost,
            sell_price=sell_net,
            roi_pct=roi,
            quantity_cap=max(1, min(buy_item.quantity, sell_quantity_cap(best_sell))),
        ))

    return sorted(opportunities, key=lambda x: x.roi_pct, reverse=True)


def optimize(budget: float, opportunities: List[Opportunity], min_roi: float = 0.5) -> Result:
    lines = []
    invested = 0.0
    total_profit = 0.0

    for opp in opportunities:
        if opp.roi_pct < min_roi:
            continue
        if invested + opp.buy_price > budget:
            continue

        qty = min(opp.quantity_cap, max(1, int((budget - invested) / opp.buy_price)))
        if qty <= 0:
            continue

        cost = opp.buy_price * qty
        profit = (opp.sell_price - opp.buy_price) * qty

        lines.append({
            "name": opp.name,
            "buy_market": opp.buy_market,
            "sell_market": opp.sell_market,
            "buy_link": opp.buy_link,
            "sell_link": opp.sell_link,
            "quantity": qty,
            "unit_cost": round(opp.buy_price, 2),
            "unit_sell": round(opp.sell_price, 2),
            "unit_profit": round(opp.sell_price - opp.buy_price, 2),
            "roi_pct": round(opp.roi_pct, 2),
        })

        invested += cost
        total_profit += profit

        if invested >= budget:
            break

    return Result(
        budget=round(budget, 2),
        invested=round(invested, 2),
        profit=round(total_profit, 2),
        roi_pct=round((total_profit / invested * 100) if invested > 0 else 0, 2),
        lines=lines,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Find best buy/sell paths for CS2 skins")
    parser.add_argument("budget", type=float)
    parser.add_argument("--currency", default=None)
    parser.add_argument("--min-roi", type=float, default=None)
    parser.add_argument("--min-price", type=float, default=None)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    setup_proxies()

    currency = args.currency or settings.currency
    min_roi = args.min_roi if args.min_roi is not None else settings.default_min_roi
    min_price = args.min_price if args.min_price is not None else settings.default_min_price

    items = collect_items(currency)
    if not items:
        print(json.dumps({"error": "No items fetched"}))
        return 1

    skip_prefixes = ("Sticker", "Sealed Graffiti", "Graffiti", "Case", "Key", "Capsule", "Operation", "Package", "Pass", "Kit", "Name Tag")
    items = [i for i in items if not any(i.name.strip().startswith(p) for p in skip_prefixes)]

    print(f"Total items: {len(items)}", file=sys.stderr)
    enrich_with_sell_prices(items)
    opportunities = build_opportunities(items)
    if min_price > 0:
        opportunities = [o for o in opportunities if o.buy_price >= min_price]
    result = optimize(args.budget, opportunities, min_roi=min_roi)

    print(json.dumps({
        "budget": result.budget,
        "invested": result.invested,
        "profit": result.profit,
        "roi_pct": result.roi_pct,
        "items_count": len(result.lines),
        "opportunities_found": len(opportunities),
        "lines": result.lines,
    }, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
