from collections import defaultdict
from typing import Dict, List

from app.core.config import settings
from app.domain.models import MarketItem, Opportunity, Result
from app.service.market.collector import collect_items, enrich_with_sell_prices, filter_market_items
from app.service.market.sell_routes import build_sell_route_options, calculate_group_fair_value


def build_opportunities(items: List[MarketItem]) -> List[Opportunity]:
    by_name: Dict[str, List[MarketItem]] = defaultdict(list)
    for item in items:
        by_name[item.name].append(item)

    opportunities: List[Opportunity] = []

    for name, group in by_name.items():
        buy_candidates = [item for item in group if item.buy_price > 0 and item.allow_as_buy]
        if not buy_candidates:
            continue
        buy_item = min(buy_candidates, key=lambda item: item.buy_price)

        sell_routes = build_sell_route_options(group, excluded_markets={buy_item.market})
        if not sell_routes:
            continue

        fair_value = calculate_group_fair_value(group)
        if not fair_value or fair_value <= 0:
            continue
        if buy_item.buy_price < fair_value * 0.30:
            continue

        best_sell = sell_routes[0]
        sell_net = best_sell.net_price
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
            quantity_cap=max(1, min(buy_item.quantity, best_sell.quantity_cap)),
        ))

    return sorted(opportunities, key=lambda item: item.roi_pct, reverse=True)


def optimize(budget: float, opportunities: List[Opportunity], min_roi: float = 0.5) -> Result:
    lines = []
    invested = 0.0
    total_profit = 0.0

    for opportunity in opportunities:
        if opportunity.roi_pct < min_roi:
            continue
        if invested + opportunity.buy_price > budget:
            continue

        qty = min(opportunity.quantity_cap, max(1, int((budget - invested) / opportunity.buy_price)))
        if qty <= 0:
            continue

        cost = opportunity.buy_price * qty
        profit = (opportunity.sell_price - opportunity.buy_price) * qty

        lines.append({
            "name": opportunity.name,
            "buy_market": opportunity.buy_market,
            "sell_market": opportunity.sell_market,
            "buy_link": opportunity.buy_link,
            "sell_link": opportunity.sell_link,
            "quantity": qty,
            "unit_cost": round(opportunity.buy_price, 2),
            "unit_sell": round(opportunity.sell_price, 2),
            "unit_profit": round(opportunity.sell_price - opportunity.buy_price, 2),
            "roi_pct": round(opportunity.roi_pct, 2),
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


def build_result_payload(
    budget: float,
    currency: str | None = None,
    min_roi: float | None = None,
    min_price: float | None = None,
) -> dict:
    currency = currency or settings.currency
    min_roi = min_roi if min_roi is not None else settings.default_min_roi
    min_price = min_price if min_price is not None else settings.default_min_price

    items = collect_items(currency)
    if not items:
        raise ValueError("No items fetched")

    items = filter_market_items(items)
    enrich_with_sell_prices(items)
    opportunities = build_opportunities(items)
    if min_price > 0:
        opportunities = [opportunity for opportunity in opportunities if opportunity.buy_price >= min_price]
    result = optimize(budget, opportunities, min_roi=min_roi)

    return {
        "budget": result.budget,
        "invested": result.invested,
        "profit": result.profit,
        "roi_pct": result.roi_pct,
        "items_count": len(result.lines),
        "opportunities_found": len(opportunities),
        "lines": result.lines,
    }
