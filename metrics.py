from typing import Any, Dict, Iterable, List, Optional, Tuple
from schemas import MarketItem

def summarize_market_counts(items: List[MarketItem]) -> Dict[str, Any]:
    by_market: Dict[str, List[MarketItem]] = {}
    for item in items:
        by_market.setdefault(item.market, []).append(item)

    summary: Dict[str, Any] = {}
    for market, group in sorted(by_market.items()):
        unique_names = {x.name for x in group if x.name}
        buy_names = {x.name for x in group if x.allow_as_buy and x.name}
        sell_names = {x.name for x in group if x.allow_as_sell and x.name and (x.sell_reference_price or 0) > 0}
        weekly_known = [x.weekly_sales_estimate for x in group if x.weekly_sales_estimate and x.weekly_sales_estimate > 0]
        depth_known = [x.market_depth_estimate for x in group if x.market_depth_estimate and x.market_depth_estimate > 0]
        summary[market] = {
            "rows": len(group),
            "unique_names": len(unique_names),
            "buy_enabled_rows": sum(1 for x in group if x.allow_as_buy),
            "sell_enabled_rows": sum(1 for x in group if x.allow_as_sell and (x.sell_reference_price or 0) > 0),
            "buy_enabled_unique_names": len(buy_names),
            "sell_enabled_unique_names": len(sell_names),
            "rows_with_weekly_sales_estimate": len(weekly_known),
            "avg_weekly_sales_estimate": round(sum(weekly_known) / len(weekly_known), 2) if weekly_known else None,
            "avg_market_depth_estimate": round(sum(depth_known) / len(depth_known), 2) if depth_known else None,
        }
    return summary

def build_overlap_stats(items: List[MarketItem]) -> Dict[str, Any]:
    by_market: Dict[str, List[MarketItem]] = {}
    for item in items:
        by_market.setdefault(item.market, []).append(item)

    markets = sorted(by_market)
    names_any = {m: {x.name for x in by_market[m] if x.name} for m in markets}
    names_buy = {m: {x.name for x in by_market[m] if x.allow_as_buy and x.name} for m in markets}
    names_sell = {m: {x.name for x in by_market[m] if x.allow_as_sell and x.name and (x.sell_reference_price or 0) > 0} for m in markets}

    overlap: Dict[str, Any] = {"pairs": {}, "directions": {}}
    for i, left in enumerate(markets):
        for right in markets[i + 1 :]:
            pair_key = f"{left} <-> {right}"
            shared = sorted(names_any[left] & names_any[right])
            overlap["pairs"][pair_key] = {
                "shared_unique_names": len(shared),
                "left_buy_right_sell_names": len(names_buy[left] & names_sell[right]),
                "right_buy_left_sell_names": len(names_buy[right] & names_sell[left]),
            }
    for left in markets:
        for right in markets:
            if left == right:
                continue
            overlap["directions"][f"{left} -> {right}"] = {
                "candidate_name_overlap": len(names_buy[left] & names_sell[right])
            }
    return overlap