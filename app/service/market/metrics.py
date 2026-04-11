from collections import defaultdict
from typing import Any, Dict, List

from app.domain.models import MarketItem


def market_stats(items: List[MarketItem]) -> Dict[str, Any]:
    by_market = defaultdict(list)
    for item in items:
        by_market[item.market].append(item)

    stats = {}
    for market, group in by_market.items():
        names = {x.name for x in group}
        stats[market] = {
            "items": len(group),
            "unique_names": len(names),
        }
    return stats
