from dataclasses import dataclass, field
from typing import Any, Dict, Optional

@dataclass
class MarketItem:
    market: str
    name: str
    buy_price: float
    quantity: int
    link: str
    buy_fee_pct: float
    sell_fee_pct: float
    withdraw_fee_pct: float
    liquidity_score: float
    volatility_score: float
    hold_days: int = 0
    sell_reference_price: Optional[float] = None
    historical_source: Optional[str] = None
    historical_points: int = 0
    allow_as_buy: bool = True
    allow_as_sell: bool = True
    weekly_sales_estimate: Optional[float] = None
    market_depth_estimate: Optional[float] = None
    extra: Dict[str, Any] = field(default_factory=dict)