import math
from collections import defaultdict
from typing import Dict, List, Set, Optional

from app.domain.models import MarketItem, Opportunity, Result
from app.service.market.sell_routes import build_sell_route_options, calculate_group_fair_value


def risk_adjusted_roi(raw_roi: float, buy_liq: float, buy_vol: float, sell_liq: float, sell_vol: float) -> float:
    liq_factor = max(0.3, min(1.0, min(buy_liq, sell_liq) / 3.0))
    vol_factor = 1.0 / (1.0 + max(buy_vol, sell_vol))
    risk_mult = math.sqrt(liq_factor * vol_factor)
    return raw_roi * risk_mult


def sell_cap_from_liquidity(sales_7d: int, max_possible: int) -> int:
    cap = sales_7d * 2
    return max(1, min(cap, max_possible))


def build_opportunities(
    items: List[MarketItem],
    *,
    buy_market_set: set | None = None,
    sell_market_set: set | None = None,
) -> List[Opportunity]:
    by_name: Dict[str, List[MarketItem]] = defaultdict(list)
    for item in items:
        by_name[item.name].append(item)

    opportunities: List[Opportunity] = []

    for name, group in by_name.items():
        buy_candidates = [item for item in group if item.buy_price > 0 and item.allow_as_buy]
        if buy_market_set:
            buy_candidates = [item for item in buy_candidates if item.market in buy_market_set]
        if not buy_candidates:
            continue
        buy_item = min(buy_candidates, key=lambda item: item.buy_price)

        sell_routes = build_sell_route_options(
            group,
            excluded_markets={buy_item.market},
            allowed_markets=sell_market_set,
        )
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
        raw_profit = sell_net - buy_cost
        raw_roi = (raw_profit / buy_cost) * 100 if buy_cost > 0 else 0

        roi = risk_adjusted_roi(raw_roi, buy_item.liquidity_score, buy_item.volatility_score, best_sell.liquidity_score, best_sell.volatility_score)

        if roi <= 0:
            continue

        icon_url = buy_item.icon_url
        max_possible = max(1, min(buy_item.quantity, best_sell.quantity_cap))
        quantity_cap = sell_cap_from_liquidity(best_sell.sales_7d, max_possible)

        opportunities.append(Opportunity(
            buy_market=buy_item.market,
            sell_market=best_sell.market,
            name=name,
            buy_link=buy_item.link,
            sell_link=best_sell.link,
            buy_price=buy_cost,
            sell_price=sell_net,
            roi_pct=roi,
            raw_roi_pct=raw_roi,
            quantity_cap=quantity_cap,
            icon_url=icon_url,
        ))

    return sorted(opportunities, key=lambda item: item.roi_pct, reverse=True)


def optimize(budget: float, opportunities: List[Opportunity], min_roi: float = 0.5) -> Result:
    lines = []
    invested = 0.0
    total_profit = 0.0
    items_count = 0.0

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
            "raw_roi_pct": round(opportunity.raw_roi_pct, 2),
            "icon_url": opportunity.icon_url,
        })

        invested += cost
        total_profit += profit
        items_count += 1

        if invested >= budget:
            break

    return Result(
        budget=round(budget, 2),
        invested=round(invested, 2),
        profit=round(total_profit, 2),
        roi_pct=round((total_profit / invested * 100) if invested > 0 else 0, 2),
        items_count=items_count,
        lines=lines,
    )



