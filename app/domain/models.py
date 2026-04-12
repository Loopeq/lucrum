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
    icon_url: Optional[str] = None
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
    raw_roi_pct: float
    quantity_cap: int
    icon_url: Optional[str] = None


@dataclass
class Result:
    budget: float
    invested: float
    profit: float
    roi_pct: float
    items_count: int
    lines: list


@dataclass
class SteamProfile:
    steam_id: str
    persona_name: str
    avatar_url: Optional[str] = None
    profile_url: Optional[str] = None


@dataclass
class SteamInventoryItem:
    key: str
    name: str
    market_hash_name: str
    quantity: int
    tradable: bool
    marketable: bool
    icon_url: Optional[str] = None
    name_color: Optional[str] = None
    item_type: Optional[str] = None
    weapon: Optional[str] = None
    exterior: Optional[str] = None
    rarity: Optional[str] = None
    collection: Optional[str] = None


@dataclass
class SteamInventorySummary:
    steam_id: str
    persona_name: str
    total_assets: int
    unique_items: int
    tradable_assets: int
    marketable_assets: int


@dataclass
class SteamInventoryResult:
    summary: SteamInventorySummary
    items: list[SteamInventoryItem]
    source: str = "live"
    notice: Optional[str] = None
    last_synced_at: Optional[str] = None


@dataclass
class SellRouteOption:
    market: str
    link: str
    gross_price: float
    net_price: float
    sell_fee_pct: float
    withdraw_fee_pct: float
    liquidity_score: float
    volatility_score: float
    quantity_cap: int
    sales_7d: int = 0


@dataclass
class InventorySellRoute:
    item_key: str
    item_name: str
    inventory_quantity: int
    tradable: bool
    marketable: bool
    best_route: Optional[SellRouteOption] = None
    routes: list[SellRouteOption] = field(default_factory=list)
    notice: Optional[str] = None


@dataclass
class InventorySellRoutesResult:
    items: list[InventorySellRoute]
    source: str = "live"
    notice: Optional[str] = None
    last_synced_at: Optional[str] = None
