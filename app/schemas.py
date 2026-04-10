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
    sell_reference_price: Optional[float] = None
    allow_as_buy: bool = True
    allow_as_sell: bool = True
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Opportunity:
    buy_market: str
    sell_market: str
    name: str
    buy_link: str
    sell_link: str
    buy_price: float
    sell_price: float
    roi_pct: float
    quantity_cap: int


@dataclass
class Result:
    budget: float
    invested: float
    profit: float
    roi_pct: float
    lines: list
