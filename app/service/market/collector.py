from __future__ import annotations

import sys
from collections import defaultdict
from typing import Dict, List

from app.core.config import settings
from app.domain.models import MarketItem
from app.infrastructure.network.http import median
from app.infrastructure.parsers.market import (
    CSFloatAdapter,
    DMarketAdapter,
    MarketCSGOAdapter,
    SkinportAdapter,
    WaxpeerAdapter,
    WhitemarketAdapter,
)

SKIP_PREFIXES = (
    "Sticker",
    "Sealed Graffiti",
    "Graffiti",
    "Case",
    "Key",
    "Capsule",
    "Operation",
    "Package",
    "Pass",
    "Kit",
    "Name Tag",
)


def collect_items(currency: str | None = None) -> List[MarketItem]:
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
        except Exception as exc:
            print(f"[{adapter.__name__}] error: {exc}", file=sys.stderr)

    try:
        dmarket = DMarketAdapter()
        if dmarket.enabled():
            fetched = dmarket.fetch()
            items.extend(fetched)
            print(f"[DMarketAdapter] fetched {len(fetched)} items", file=sys.stderr)
    except Exception as exc:
        print(f"[DMarketAdapter] error: {exc}", file=sys.stderr)

    return items


def enrich_with_sell_prices(items: List[MarketItem]) -> None:
    by_name: Dict[str, List[MarketItem]] = defaultdict(list)
    for item in items:
        by_name[item.name].append(item)

    for group in by_name.values():
        sell_refs = [item.sell_reference_price for item in group if item.sell_reference_price and item.sell_reference_price > 0]
        if not sell_refs:
            continue
        reference_price = median(sell_refs)
        if not reference_price:
            continue
        for item in group:
            if not item.sell_reference_price:
                item.sell_reference_price = reference_price


def filter_market_items(items: List[MarketItem]) -> List[MarketItem]:
    filtered = [item for item in items if not any(item.name.strip().startswith(prefix) for prefix in SKIP_PREFIXES)]
    print(f"Total items: {len(filtered)}", file=sys.stderr)
    return filtered
