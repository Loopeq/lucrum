from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from app.infrastructure.network.http import clamp


@dataclass
class SellParamsInput:
    median_7d: Optional[float] = None
    median_30d: Optional[float] = None
    median_90d: Optional[float] = None
    suggested_price: Optional[float] = None
    median_price: Optional[float] = None
    min_7d: Optional[float] = None
    min_30d: Optional[float] = None
    min_90d: Optional[float] = None
    max_7d: Optional[float] = None
    max_30d: Optional[float] = None
    sales_7d: int = 0
    qty: int = 0


def resolve_median(params: SellParamsInput) -> Optional[float]:
    for val in (params.median_7d, params.median_30d, params.median_90d,
                params.suggested_price, params.median_price):
        if val is not None and val > 0:
            return val
    return None


def resolve_min(params: SellParamsInput) -> Optional[float]:
    for val in (params.min_7d, params.min_30d, params.min_90d):
        if val is not None and val > 0:
            return val
    return None


def calculate_sell_reference_price(params: SellParamsInput) -> Optional[float]:
    median_7d = params.median_7d if params.median_7d and params.median_7d > 0 else None
    median_30d = params.median_30d if params.median_30d and params.median_30d > 0 else None
    median_90d = params.median_90d if params.median_90d and params.median_90d > 0 else None
    suggested = params.suggested_price if params.suggested_price and params.suggested_price > 0 else None
    median_p = params.median_price if params.median_price and params.median_price > 0 else None

    min_7d = params.min_7d if params.min_7d and params.min_7d > 0 else None
    min_30d = params.min_30d if params.min_30d and params.min_30d > 0 else None
    min_90d = params.min_90d if params.min_90d and params.min_90d > 0 else None

    fallback_median = median_7d or median_30d or median_90d or suggested or median_p
    if not fallback_median:
        return None

    fallback_min = min_7d or min_30d or min_90d

    available_medians = [v for v in (median_7d, median_30d) if v is not None]

    if median_7d and min_7d:
        weighted_median = 0.5 * median_7d + 0.3 * (median_30d or median_7d) + 0.2 * min_7d
    elif median_7d and not min_7d:
        if available_medians:
            total_weight = 0.5 + 0.3
            weighted_median = (0.5 * median_7d + 0.3 * (median_30d or median_7d)) / total_weight
        else:
            weighted_median = median_7d
    elif median_30d and min_30d:
        weighted_median = 0.7 * median_30d + 0.3 * min_30d
    elif median_30d:
        weighted_median = median_30d
    elif fallback_min:
        median_weight = 0.7
        min_weight = 0.3
        weighted_median = median_weight * fallback_median + min_weight * fallback_min
    else:
        weighted_median = fallback_median

    trend_denom = median_30d or median_90d or suggested or median_p
    if median_7d and trend_denom and trend_denom > 0:
        trend = median_7d / trend_denom
    else:
        trend = 1.0

    trend_discount = max(0.0, 1.0 - trend) * 0.5
    sales_7d = max(params.sales_7d, 0)
    volume_discount = 0.05 / (1.0 + sales_7d / 10.0)

    sell_ref = weighted_median * (1.0 - trend_discount - volume_discount)
    return max(sell_ref, 0.0) if sell_ref else fallback_median


def calculate_liquidity_score(params: SellParamsInput) -> float:
    sales_7d = max(params.sales_7d, 0)
    qty = max(params.qty, 1)

    turnover_rate = sales_7d / qty

    return clamp(math.log1p(sales_7d) * min(1.0, turnover_rate * 2.0), 0.3, 5.0)


def calculate_volatility_score(params: SellParamsInput) -> float:
    median_7d = params.median_7d if params.median_7d and params.median_7d > 0 else None
    median_30d = params.median_30d if params.median_30d and params.median_30d > 0 else None

    spread_7d = None
    if median_7d and median_7d > 0 and params.max_7d is not None and params.min_7d is not None:
        spread_7d = (params.max_7d - params.min_7d) / median_7d

    spread_30d = None
    if median_30d and median_30d > 0 and params.max_30d is not None and params.min_30d is not None:
        spread_30d = (params.max_30d - params.min_30d) / median_30d

    if spread_7d is not None and spread_30d is not None:
        return clamp(0.7 * spread_7d + 0.3 * spread_30d, 0.1, 3.0)
    if spread_7d is not None:
        return clamp(spread_7d, 0.1, 3.0)
    if spread_30d is not None:
        return clamp(spread_30d, 0.1, 3.0)

    return 0.5