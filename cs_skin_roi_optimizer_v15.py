from __future__ import annotations

import argparse
import json
import math
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlencode

from schemas import MarketItem
from metrics import summarize_market_counts, build_overlap_stats

import requests

import brotli

@dataclass
class Opportunity:
    item_name: str
    buy_market: str
    sell_market: str
    buy_link: str
    sell_link: str
    unit_cost: float
    unit_net_exit: float
    unit_profit: float
    roi_pct: float
    risk_penalty: float
    risk_adjusted_roi_pct: float
    quantity_cap: int
    buy_fee_pct: float
    sell_fee_pct: float
    withdraw_fee_pct: float
    liquidity_score: float
    volatility_score: float
    hold_days: int
    sell_reference_price_used: float = 0.0
    weekly_sales_limit_used: int = 0
    historical_source: Optional[str] = None
    historical_points: int = 0


@dataclass
class PortfolioLine:
    path: List[Any]  # [buy_link, sell_link, buy_market, sell_market, qty]
    buy_link: str
    sell_link: str
    unit_cost: float
    unit_net_exit: float
    unit_profit: float
    quantity: int
    expected_roi_pct: float
    risk_adjusted_roi_pct: float
    buy_market: str
    sell_market: str
    item_name: str
    sell_reference_price_used: float = 0.0
    weekly_sales_limit_used: int = 0
    historical_source: Optional[str] = None
    historical_points: int = 0


@dataclass
class PortfolioResult:
    budget: float
    invested: float
    expected_profit: float
    expected_roi_pct: float
    lines: List[PortfolioLine]
    evaluated_opportunities: int
    notes: List[str]
    market_counts: Dict[str, Any] = field(default_factory=dict)
    overlap_stats: Dict[str, Any] = field(default_factory=dict)


SESSION = requests.Session()
SESSION.headers.update(
    {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/135.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
    }
)


def clamp(v: float, low: float, high: float) -> float:
    return max(low, min(high, v))


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return default
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_price_text(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    allowed = set("0123456789,.-")
    cleaned = "".join(ch for ch in text if ch in allowed)
    if not cleaned:
        return None
    if cleaned.count(",") == 1 and cleaned.count(".") == 0:
        cleaned = cleaned.replace(",", ".")
    elif cleaned.count(",") > 0 and cleaned.count(".") > 0:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def log_liquidity(x: float) -> float:
    return max(0.25, math.log1p(max(0.0, x)))


def combined_liquidity_score(depth_estimate: Optional[float], weekly_sales_estimate: Optional[float]) -> float:
    depth = max(0.0, safe_float(depth_estimate, 0.0) or 0.0)
    weekly = max(0.0, safe_float(weekly_sales_estimate, 0.0) or 0.0)
    if weekly > 0 and depth > 0:
        return max(0.25, 0.35 * log_liquidity(depth) + 0.65 * log_liquidity(weekly))
    if weekly > 0:
        return log_liquidity(weekly)
    if depth > 0:
        return log_liquidity(depth)
    return 0.25


def conservative_liquidity_cap(*values: Optional[float], min_when_known: int = 1) -> Optional[int]:
    known = [max(0.0, safe_float(v, 0.0) or 0.0) for v in values if safe_float(v, None) is not None]
    known = [v for v in known if v > 0]
    if not known:
        return None
    cap = int(math.floor(min(known)))
    return max(min_when_known, cap)


def compute_volatility_from_prices(prices: List[float]) -> Tuple[float, int]:
    clean = [p for p in prices if p and p > 0]
    if len(clean) < 3:
        return 0.35, len(clean)
    returns: List[float] = []
    for i in range(1, len(clean)):
        prev = clean[i - 1]
        curr = clean[i]
        if prev > 0 and curr > 0:
            returns.append(math.log(curr / prev))
    if len(returns) < 2:
        return 0.35, len(clean)
    mean_r = sum(returns) / len(returns)
    var = sum((r - mean_r) ** 2 for r in returns) / max(1, len(returns) - 1)
    sigma = math.sqrt(var)
    return clamp(sigma * 8.0, 0.02, 1.0), len(clean)


def median_price(prices: List[float]) -> Optional[float]:
    clean = sorted(p for p in prices if p and p > 0)
    if not clean:
        return None
    mid = len(clean) // 2
    if len(clean) % 2 == 1:
        return clean[mid]
    return (clean[mid - 1] + clean[mid]) / 2.0


def percentile_price(prices: List[float], q: float) -> Optional[float]:
    clean = sorted(p for p in prices if p and p > 0)
    if not clean:
        return None
    q = clamp(q, 0.0, 1.0)
    if len(clean) == 1:
        return clean[0]
    pos = q * (len(clean) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return clean[lo]
    frac = pos - lo
    return clean[lo] * (1.0 - frac) + clean[hi] * frac


def filter_outliers_iqr(prices: List[float]) -> Tuple[List[float], int]:
    clean = [p for p in prices if p and p > 0]
    if len(clean) < 4:
        return clean, 0
    q1 = percentile_price(clean, 0.25)
    q3 = percentile_price(clean, 0.75)
    if q1 is None or q3 is None:
        return clean, 0
    iqr = q3 - q1
    if iqr <= 0:
        return clean, 0
    low = q1 - 1.5 * iqr
    high = q3 + 1.5 * iqr
    filtered = [p for p in clean if low <= p <= high]
    removed = len(clean) - len(filtered)
    return (filtered or clean), removed


def robust_recent_sales_reference(prices: List[float]) -> Tuple[Optional[float], int, int]:
    clean = [p for p in prices if p and p > 0]
    if not clean:
        return None, 0, 0
    recent = clean[-20:]
    filtered, removed = filter_outliers_iqr(recent)
    p40 = percentile_price(filtered, 0.40)
    med = median_price(filtered)
    candidates = [x for x in (p40, med) if x is not None and x > 0]
    reference = min(candidates) if candidates else None
    return reference, len(recent), removed






ALLOWED_SKIN_FAMILIES = {
    "AK-47", "AUG", "AWP", "Bayonet", "Bowie Knife", "Broken Fang Gloves", "Butterfly Knife",
    "CZ75-Auto", "Classic Knife", "Desert Eagle", "Driver Gloves", "Dual Berettas", "FAMAS",
    "Falchion Knife", "Five-SeveN", "Flip Knife", "G3SG1", "Galil AR", "Glock-18", "Gut Knife",
    "Hand Wraps", "Huntsman Knife", "Hydra Gloves", "Karambit", "Knife", "Kukri Knife",
    "M249", "M4A1-S", "M4A4", "MAC-10", "MAG-7", "M9 Bayonet", "MP5-SD", "MP7", "MP9",
    "Moto Gloves", "Navaja Knife", "Negev", "Nomad Knife", "Nova", "P2000", "P250", "P90",
    "PP-Bizon", "Paracord Knife", "R8 Revolver", "SCAR-20", "SG 553", "SSG 08",
    "Sawed-Off", "Shadow Daggers", "Skeleton Knife", "Specialist Gloves", "Sport Gloves",
    "Stiletto Knife", "Survival Knife", "Talon Knife", "Tec-9", "UMP-45", "USP-S",
    "Ursus Knife", "XM1014", "Zeus x27",
}

CUSTOMIZATION_KEYS = {
    "stickers", "sticker", "appliedstickers", "applied_stickers",
    "keychains", "keychain", "charms", "charm",
    "patches", "patch",
    "nametag", "name_tag", "customname", "custom_name",
}

SOUVENIR_KEYS = {"issouvenir", "is_souvenir", "souvenir"}


def normalize_skin_family(name: str) -> Optional[str]:
    if not name or " | " not in name:
        return None
    family = name.split(" | ", 1)[0].strip()
    changed = True
    while changed:
        changed = False
        for prefix in ("★ ", "StatTrak™ ", "Souvenir "):
            if family.startswith(prefix):
                family = family[len(prefix):].strip()
                changed = True
    return family or None


def is_clean_skin_name(name: str) -> bool:
    if not name or name.strip().startswith("Souvenir "):
        return False
    family = normalize_skin_family(name)
    return bool(family and family in ALLOWED_SKIN_FAMILIES)


def _has_attached_customizations(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        if not value:
            return False
        return any(_has_attached_customizations(v) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_has_attached_customizations(v) for v in value)
    return True


def listing_has_customizations(*sources: Any) -> bool:
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            lk = str(key).lower().replace("-", "").replace(" ", "").replace(".", "")
            if lk in SOUVENIR_KEYS and _has_attached_customizations(value):
                return True
            if lk in CUSTOMIZATION_KEYS and _has_attached_customizations(value):
                return True
            if isinstance(value, dict) and listing_has_customizations(value):
                return True
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict) and listing_has_customizations(item):
                        return True
    return False


def is_clean_market_item(item: MarketItem) -> bool:
    if not is_clean_skin_name(item.name):
        return False
    if listing_has_customizations(item.extra):
        return False
    return True

def consensus_anchor_for_group(group: List[MarketItem]) -> Optional[float]:
    """
    Conservative cross-market anchor for an item name.

    Uses a blend of current buy prices from all markets plus only validated sell references
    (history/live-sales/weekly-sales-backed). Outliers are filtered before taking a lower
    robust reference.
    """
    prices: List[float] = []
    for item in group:
        if item.buy_price and item.buy_price > 0:
            prices.append(float(item.buy_price))
        validated_sell = bool(
            (item.historical_points and item.historical_points > 0)
            or (item.weekly_sales_estimate and item.weekly_sales_estimate > 0)
            or item.extra.get("skinport_live_recent_sales_ref")
        )
        if validated_sell and item.sell_reference_price and item.sell_reference_price > 0:
            prices.append(float(item.sell_reference_price))
    if len(prices) < 2:
        return median_price(prices)
    filtered, _ = filter_outliers_iqr(prices)
    p35 = percentile_price(filtered, 0.35)
    med = median_price(filtered)
    candidates = [p for p in (p35, med) if p and p > 0]
    return min(candidates) if candidates else median_price(filtered)


def market_buy_anchor_for_name(
    items: List[MarketItem],
    name: str,
    *,
    exclude_market: Optional[str] = None,
) -> Optional[float]:
    preferred = [
        float(item.buy_price)
        for item in items
        if item.name == name and item.buy_price and item.buy_price > 0 and item.market != exclude_market
    ]
    prices = preferred or [
        float(item.buy_price)
        for item in items
        if item.name == name and item.buy_price and item.buy_price > 0
    ]
    if not prices:
        return None
    if len(prices) < 2:
        return median_price(prices)
    filtered, _ = filter_outliers_iqr(prices)
    p35 = percentile_price(filtered, 0.35)
    med = median_price(filtered)
    candidates = [p for p in (p35, med) if p and p > 0]
    return min(candidates) if candidates else median_price(filtered)

class HTTPErrorWithContext(RuntimeError):
    pass


def _response_preview(resp: requests.Response, limit: int = 240) -> str:
    content_type = resp.headers.get("content-type", "")
    try:
        txt = resp.text
    except Exception:
        try:
            txt = resp.content[:limit].decode("utf-8", errors="replace")
        except Exception:
            txt = "<binary>"
    txt = txt.replace("\n", " ").replace("\r", " ")
    return f"status={resp.status_code}, content-type={content_type!r}, body={txt[:limit]!r}"


def _decode_possible_brotli(resp: requests.Response) -> str:
    raw = resp.content
    encoding = (resp.headers.get("content-encoding") or "").lower().strip()
    if encoding == "br":
        if brotli is None:
            raise HTTPErrorWithContext(
                "Response is Brotli-compressed, but Python package 'brotli' is not installed."
            )
        try:
            return brotli.decompress(raw).decode("utf-8", errors="replace")
        except Exception as exc:
            raise HTTPErrorWithContext(f"Failed to decompress Brotli response: {exc}") from exc
    try:
        return raw.decode(resp.encoding or "utf-8", errors="replace")
    except Exception:
        return raw.decode("utf-8", errors="replace")


def request_json(
    method: str,
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 30,
    retries: int = 2,
) -> Any:
    last_error: Optional[Exception] = None
    merged_headers = dict(SESSION.headers)
    if headers:
        merged_headers.update(headers)

    for attempt in range(retries + 1):
        try:
            resp = SESSION.request(method, url, params=params, headers=merged_headers, timeout=timeout)
            if resp.status_code >= 400:
                raise HTTPErrorWithContext(_response_preview(resp))
            try:
                return resp.json()
            except ValueError:
                text = _decode_possible_brotli(resp)
                try:
                    return json.loads(text)
                except json.JSONDecodeError as exc:
                    raise HTTPErrorWithContext(f"Invalid JSON payload. {_response_preview(resp)}") from exc
        except (requests.RequestException, HTTPErrorWithContext) as exc:
            last_error = exc
            if attempt >= retries:
                break
            time.sleep(1.2 * (attempt + 1))
    assert last_error is not None
    raise last_error


def steam_currency_code(currency: str) -> int:
    mapping = {
        "USD": 1,
        "GBP": 2,
        "EUR": 3,
        "CHF": 4,
        "RUB": 5,
        "PLN": 6,
        "BRL": 7,
        "JPY": 8,
        "NOK": 9,
        "IDR": 10,
        "MYR": 11,
        "PHP": 12,
        "SGD": 13,
        "THB": 14,
        "VND": 15,
        "KRW": 16,
        "TRY": 17,
        "UAH": 18,
        "MXN": 19,
        "CAD": 20,
        "AUD": 21,
        "NZD": 22,
        "CNY": 23,
        "INR": 24,
        "CLP": 25,
        "PEN": 26,
        "COP": 27,
        "ZAR": 28,
        "HKD": 29,
        "TWD": 30,
        "SAR": 31,
        "AED": 32,
        "SEK": 34,
        "ARS": 35,
        "ILS": 36,
        "KZT": 37,
        "KWD": 38,
        "QAR": 39,
        "CRC": 40,
        "UYU": 41,
        "BGN": 42,
        "HRK": 43,
        "CZK": 44,
        "DKK": 45,
        "HUF": 46,
        "RON": 47,
    }
    return mapping.get(currency.upper(), 3)


class SkinportAdapter:
    name = "Skinport"

    def __init__(
        self,
        currency: str = "EUR",
        sell_fee_pct: float = 0.08,
        high_tier_sell_fee_pct: float = 0.06,
        high_tier_threshold: float = 1000.0,
        withdraw_fee_pct: float = 0.0,
    ) -> None:
        self.currency = currency
        self.sell_fee_pct = sell_fee_pct
        self.high_tier_sell_fee_pct = high_tier_sell_fee_pct
        self.high_tier_threshold = high_tier_threshold
        self.withdraw_fee_pct = withdraw_fee_pct

    def fetch(self) -> List[MarketItem]:
        payload = request_json(
            "GET",
            "https://api.skinport.com/v1/items",
            params={"app_id": 730, "currency": self.currency, "tradable": 1},
            headers={"Accept-Encoding": "br"},
            timeout=45,
        )
        if not isinstance(payload, list):
            raise HTTPErrorWithContext(f"Unexpected Skinport payload type: {type(payload).__name__}")

        ranked_rows = sorted(
            payload,
            key=lambda row: (
                int((row or {}).get("quantity") or 0),
                safe_float((row or {}).get("median_price"))
                or safe_float((row or {}).get("suggested_price"))
                or safe_float((row or {}).get("min_price"))
                or 0.0,
            ),
            reverse=True,
        )

        items: List[MarketItem] = []
        for row in ranked_rows:
            min_price = safe_float(row.get("min_price"))
            qty = int(row.get("quantity") or 0)
            if not min_price or qty <= 0:
                continue
            name = row.get("market_hash_name") or ""
            if not name or not is_clean_skin_name(name) or listing_has_customizations(row):
                continue
            suggested = safe_float(row.get("suggested_price"))
            median = safe_float(row.get("median_price"))
            ref = min_price
            anchor = median or suggested or min_price
            vol_proxy = abs((min_price - anchor) / anchor) if anchor else 0.25
            items.append(
                MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=min_price,
                    quantity=qty,
                    link=row.get("item_page") or row.get("market_page") or "https://skinport.com/",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.high_tier_sell_fee_pct if min_price >= self.high_tier_threshold else self.sell_fee_pct,
                    withdraw_fee_pct=self.withdraw_fee_pct,
                    liquidity_score=combined_liquidity_score(qty, None),
                    volatility_score=clamp(vol_proxy, 0.02, 1.0),
                    sell_reference_price=None,
                    allow_as_sell=False,
                    weekly_sales_estimate=None,
                    market_depth_estimate=qty,
                    extra={
                        "source": "items",
                        "suggested_price": suggested,
                        "median_price": median,
                        "quantity": qty,
                        "skinport_lowest_ask": min_price,
                    },
                )
            )
        return items

    def fetch_history(self, names: List[str]) -> Dict[str, Dict[str, Any]]:
        if not names:
            return {}
        payload = request_json(
            "GET",
            "https://api.skinport.com/v1/sales/history",
            params={"app_id": 730, "currency": self.currency, "market_hash_name": ",".join(names)},
            headers={"Accept-Encoding": "br"},
            timeout=45,
        )
        if not isinstance(payload, list):
            raise HTTPErrorWithContext(f"Unexpected Skinport history payload type: {type(payload).__name__}")

        result: Dict[str, Dict[str, Any]] = {}
        for row in payload:
            name = row.get("market_hash_name")
            if not name:
                continue
            prices: List[float] = []
            for key in ("last_24_hours", "last_7_days", "last_30_days", "last_90_days"):
                block = row.get(key) or {}
                med = safe_float(block.get("median"))
                avg = safe_float(block.get("average"))
                for p in (med, avg):
                    if p and p > 0:
                        prices.append(p)
            vol, pts = compute_volatility_from_prices(prices)
            block7 = row.get("last_7_days") or {}
            result[name] = {
                "volatility": vol,
                "points": pts,
                "source": "skinport_sales_history",
                "median_7d": safe_float(block7.get("median")) or safe_float((row.get("last_30_days") or {}).get("median")),
                "volume_7d": safe_float(block7.get("volume")),
            }
        return result


class MarketCSGOAdapter:
    name = "Market.CSGO"

    def __init__(
        self,
        currency: str = "EUR",
        sell_fee_pct: float = 0.02,
        withdraw_fee_pct: float = 0.0,
        hold_days: int = 7,
    ) -> None:
        self.currency = currency.upper()
        self.sell_fee_pct = sell_fee_pct
        self.withdraw_fee_pct = withdraw_fee_pct
        self.hold_days = hold_days
        self._history_map_cache: Optional[Dict[str, int]] = None

    def fetch(self) -> List[MarketItem]:
        payload = request_json(
            "GET",
            f"https://market.csgo.com/api/v2/prices/class_instance/{self.currency}.json",
            timeout=45,
        )
        if not isinstance(payload, dict):
            raise HTTPErrorWithContext(f"Unexpected Market.CSGO payload type: {type(payload).__name__}")
        raw_items = payload.get("items") or {}
        if not isinstance(raw_items, dict):
            raise HTTPErrorWithContext("Unexpected Market.CSGO items payload.")
        ranked_rows = sorted(
            list(raw_items.values()),
            key=lambda row: (
                1 if safe_float((row or {}).get("buy_order")) else 0,
                safe_float((row or {}).get("popularity_7d")) or 0.0,
                safe_float((row or {}).get("avg_price")) or safe_float((row or {}).get("price")) or 0.0,
            ),
            reverse=True,
        )
        items: List[MarketItem] = []
        for row in ranked_rows:
            if not isinstance(row, dict):
                continue
            name = row.get("market_hash_name") or row.get("hash_name") or ""
            ask = safe_float(row.get("price"))
            buy_order = safe_float(row.get("buy_order"))
            avg_price = safe_float(row.get("avg_price"))
            popularity_7d = safe_float(row.get("popularity_7d")) or 0.0
            if not name or not ask or ask <= 0 or not is_clean_skin_name(name) or listing_has_customizations(row):
                continue
            ref = buy_order if buy_order and buy_order > 0 else None
            anchor = ref or avg_price or ask
            vol_proxy = abs((ask - anchor) / anchor) if anchor and anchor > 0 else 0.25
            qty_proxy = max(1, int(popularity_7d)) if popularity_7d > 0 else 1
            items.append(
                MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=ask,
                    quantity=qty_proxy,
                    link=f"https://market.csgo.com/en/?search={quote(name)}",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee_pct,
                    withdraw_fee_pct=self.withdraw_fee_pct,
                    liquidity_score=combined_liquidity_score(popularity_7d if popularity_7d > 0 else qty_proxy, popularity_7d),
                    volatility_score=clamp(vol_proxy, 0.02, 1.0),
                    hold_days=self.hold_days,
                    sell_reference_price=ref,
                    allow_as_sell=bool(ref and ref > 0),
                    weekly_sales_estimate=popularity_7d if popularity_7d > 0 else None,
                    market_depth_estimate=qty_proxy,
                    extra={
                        "source": "prices_class_instance",
                        "avg_price": avg_price,
                        "buy_order": buy_order,
                        "popularity_7d": popularity_7d,
                    },
                )
            )
        return items

    def _history_map(self) -> Dict[str, int]:
        if self._history_map_cache is not None:
            return self._history_map_cache
        payload = request_json("GET", "https://market.csgo.com/api/v2/full-history/all.json", timeout=45)
        history = payload.get("history") if isinstance(payload, dict) else None
        if not isinstance(history, dict):
            raise HTTPErrorWithContext("Unexpected Market.CSGO history map payload.")
        self._history_map_cache = {str(k): int(v) for k, v in history.items()}
        return self._history_map_cache

    def fetch_history(self, names: List[str]) -> Dict[str, Dict[str, Any]]:
        if not names:
            return {}
        history_map = self._history_map()
        idx = {"RUB": 1, "USD": 2, "EUR": 3}.get(self.currency, 3)
        result: Dict[str, Dict[str, Any]] = {}
        for name in names:
            item_id = history_map.get(name)
            if not item_id:
                continue
            try:
                payload = request_json(
                    "GET",
                    f"https://market.csgo.com/api/v2/full-history/{item_id}.json",
                    timeout=45,
                    retries=1,
                )
            except Exception:
                continue
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, dict):
                continue
            history_rows = data.get("history") or []
            prices: List[float] = []
            for row in history_rows:
                if isinstance(row, list) and len(row) > idx:
                    p = safe_float(row[idx])
                    if p and p > 0:
                        prices.append(p)
            vol, pts = compute_volatility_from_prices(prices)
            avg7d = safe_float((data.get("average7d") or {}).get(self.currency))
            avg30d = safe_float((data.get("average30d") or {}).get(self.currency))
            sales7d = safe_float((data.get("sales7d") or {}).get(self.currency))
            result[name] = {
                "volatility": vol,
                "points": pts,
                "source": "marketcsgo_full_history",
                "median_7d": avg7d or avg30d or safe_float((data.get("average") or {}).get(self.currency)),
                "volume_7d": sales7d,
            }
        return result


class WaxpeerAdapter:
    name = "Waxpeer"

    def __init__(
        self,
        currency: str = "USD",
        allow_as_sell: bool = False,
        sell_fee_pct: float = 0.05,
        withdraw_fee_pct: float = 0.0,
    ) -> None:
        self.currency = currency.upper()
        self.allow_as_sell = allow_as_sell
        self.sell_fee_pct = sell_fee_pct
        self.withdraw_fee_pct = withdraw_fee_pct
        self.api_key = os.getenv("WAXPEER_API_KEY", "").strip()

    def fetch(self) -> List[MarketItem]:
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = self.api_key
            headers["X-Api-Key"] = self.api_key
        payload = request_json(
            "GET",
            "https://api.waxpeer.com/v1/prices/snapshot",
            params={"game": "csgo"},
            headers=headers or None,
            timeout=45,
            retries=1,
        )
        rows: Any = payload
        if isinstance(payload, dict):
            for key in ("data", "items", "result", "results"):
                candidate = payload.get(key)
                if isinstance(candidate, list):
                    rows = candidate
                    break
                if isinstance(candidate, dict):
                    rows = list(candidate.values())
                    break
        if isinstance(rows, dict):
            rows = list(rows.values())
        if not isinstance(rows, list):
            raise HTTPErrorWithContext(f"Unexpected Waxpeer payload type: {type(payload).__name__}")

        ranked_rows = sorted(
            rows,
            key=lambda row: (
                int(safe_float((row or {}).get("count")) or safe_float((row or {}).get("quantity")) or safe_float((row or {}).get("amount")) or 1),
                safe_float((row or {}).get("steam_price"))
                or safe_float((row or {}).get("steamPrice"))
                or safe_float((row or {}).get("suggested_price"))
                or safe_float((row or {}).get("min"))
                or safe_float((row or {}).get("min_price"))
                or safe_float((row or {}).get("lowest_price"))
                or safe_float((row or {}).get("price"))
                or 0.0,
            ),
            reverse=True,
        )

        items: List[MarketItem] = []
        for row in ranked_rows:
            if not isinstance(row, dict):
                continue
            name = (
                row.get("market_hash_name")
                or row.get("name")
                or row.get("item_name")
                or row.get("market_name")
                or ""
            )
            min_price = (
                safe_float(row.get("min"))
                or safe_float(row.get("min_price"))
                or safe_float(row.get("lowest_price"))
                or safe_float(row.get("price"))
            )
            if not name or not min_price or min_price <= 0 or not is_clean_skin_name(name) or listing_has_customizations(row):
                continue
            count = int(
                safe_float(row.get("count"))
                or safe_float(row.get("quantity"))
                or safe_float(row.get("amount"))
                or 1
            )
            steam_price = (
                safe_float(row.get("steam_price"))
                or safe_float(row.get("steamPrice"))
                or safe_float(row.get("suggested_price"))
            )
            vol_proxy = abs((min_price - steam_price) / steam_price) if steam_price and steam_price > 0 else 0.22
            items.append(
                MarketItem(
                    market=self.name,
                    name=name,
                    buy_price=min_price,
                    quantity=max(1, count),
                    link=f"https://waxpeer.com/market?search={quote(name)}",
                    buy_fee_pct=0.0,
                    sell_fee_pct=self.sell_fee_pct,
                    withdraw_fee_pct=self.withdraw_fee_pct,
                    liquidity_score=combined_liquidity_score(count if count > 0 else 1, None),
                    volatility_score=clamp(vol_proxy, 0.03, 1.0),
                    sell_reference_price=min_price if self.allow_as_sell else None,
                    allow_as_buy=True,
                    allow_as_sell=self.allow_as_sell,
                    weekly_sales_estimate=None,
                    market_depth_estimate=count if count > 0 else 1,
                    extra={
                        "source": "waxpeer_prices_snapshot",
                        "steam_price": steam_price,
                        "count": count,
                    },
                )
            )
        return items


class SteamReferenceAdapter:
    name = "Steam"

    def __init__(
        self,
        currency: str = "EUR",
        steam_sell_fee_pct: float = 0.15,
        cash_ratio: float = 0.72,
        app_id: int = 730,
    ) -> None:
        self.currency = currency.upper()
        self.currency_code = steam_currency_code(self.currency)
        self.steam_sell_fee_pct = steam_sell_fee_pct
        self.cash_ratio = clamp(cash_ratio, 0.01, 1.0)
        self.app_id = app_id
        self.cookie = os.getenv("STEAM_COOKIE", "").strip()

    def _overview(self, name: str) -> Optional[Dict[str, Any]]:
        payload = request_json(
            "GET",
            "https://steamcommunity.com/market/priceoverview/",
            params={"appid": self.app_id, "market_hash_name": name, "currency": self.currency_code},
            timeout=25,
            retries=1,
        )
        if not isinstance(payload, dict) or not payload.get("success"):
            return None
        lowest = parse_price_text(payload.get("lowest_price"))
        median = parse_price_text(payload.get("median_price"))
        volume = safe_float(str(payload.get("volume", "0")).replace(",", "").replace(".", ""))
        ref = median or lowest
        if not ref or ref <= 0:
            return None
        return {
            "price": ref,
            "volume": volume or 0.0,
            "lowest_price": lowest,
            "median_price": median,
        }

    def _history(self, name: str) -> Tuple[Optional[float], int]:
        if not self.cookie:
            return None, 0
        headers = {"Cookie": self.cookie}
        payload = request_json(
            "GET",
            "https://steamcommunity.com/market/pricehistory/",
            params={"appid": self.app_id, "market_hash_name": name},
            headers=headers,
            timeout=25,
            retries=1,
        )
        prices: List[float] = []
        if isinstance(payload, dict):
            for row in payload.get("prices") or []:
                if isinstance(row, list) and len(row) >= 2:
                    p = parse_price_text(row[1])
                    if p and p > 0:
                        prices.append(p)
        vol, pts = compute_volatility_from_prices(prices)
        return (vol if pts else None), pts

    def fetch_items(self, names: List[str]) -> List[MarketItem]:
        items: List[MarketItem] = []
        for name in names:
            if not is_clean_skin_name(name):
                continue
            try:
                overview = self._overview(name)
            except Exception:
                continue
            if not overview:
                continue
            try:
                hist_vol, hist_pts = self._history(name)
            except Exception:
                hist_vol, hist_pts = None, 0
            volume = overview["volume"]
            item = MarketItem(
                market=self.name,
                name=name,
                buy_price=overview["price"],
                quantity=max(1, int(volume) if volume else 1),
                link=(
                    "https://steamcommunity.com/market/listings/"
                    f"{self.app_id}/{quote(name, safe='')}"
                ),
                buy_fee_pct=0.0,
                sell_fee_pct=self.steam_sell_fee_pct,
                withdraw_fee_pct=(1.0 - self.cash_ratio),
                liquidity_score=log_liquidity(volume if volume > 0 else 1.0),
                volatility_score=hist_vol if hist_vol is not None else 0.35,
                hold_days=0,
                sell_reference_price=overview["price"],
                historical_source="steam_pricehistory" if hist_pts else "steam_priceoverview",
                historical_points=hist_pts,
                allow_as_buy=False,
                allow_as_sell=True,
                extra={
                    "lowest_price": overview.get("lowest_price"),
                    "median_price": overview.get("median_price"),
                    "volume": volume,
                },
            )
            items.append(item)
            time.sleep(0.15)
        return items


class CSFloatAdapter:
    name = "CSFloat"

    def __init__(self, pages: int = 3, limit_per_page: int = 50, steam_cash_ratio: float = 0.75) -> None:
        self.pages = pages
        self.limit_per_page = min(limit_per_page, 50)
        self.steam_cash_ratio = steam_cash_ratio
        self.api_key = os.getenv("CSFLOAT_API_KEY", "").strip()

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Origin": "https://csfloat.com",
            "Referer": "https://csfloat.com/search",
        }
        if self.api_key:
            headers["Authorization"] = self.api_key
        return headers

    def fetch(self) -> List[MarketItem]:
        url = "https://csfloat.com/api/v1/listings"
        items: List[MarketItem] = []
        cursor: Optional[str] = None
        for _ in range(self.pages):
            params: Dict[str, Any] = {"limit": self.limit_per_page, "sort_by": "best_deal", "type": "buy_now"}
            if cursor:
                params["cursor"] = cursor
            payload = request_json("GET", url, params=params, headers=self._headers(), timeout=30, retries=1)
            data = payload if isinstance(payload, list) else payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, list) or not data:
                break
            for row in data:
                item = row.get("item", {})
                name = item.get("market_hash_name")
                price_cents = row.get("price")
                if not name or not price_cents or not is_clean_skin_name(name) or listing_has_customizations(row, item):
                    continue
                buy_price = float(price_cents) / 100.0
                scm = item.get("scm") or {}
                scm_price_cents = scm.get("price")
                scm_volume = int(scm.get("volume") or 0)
                sell_reference_price = None
                if scm_price_cents:
                    sell_reference_price = (float(scm_price_cents) / 100.0) * self.steam_cash_ratio
                verified_trades = int(((row.get("seller") or {}).get("statistics") or {}).get("total_verified_trades") or 0)
                vol = 0.3
                if sell_reference_price and sell_reference_price > 0:
                    vol = abs((buy_price - sell_reference_price) / sell_reference_price)
                items.append(
                    MarketItem(
                        market=self.name,
                        name=name,
                        buy_price=buy_price,
                        quantity=1,
                        link=f"https://csfloat.com/item/{row.get('id')}" if row.get("id") else "https://csfloat.com/",
                        buy_fee_pct=0.0,
                        sell_fee_pct=0.02,
                        withdraw_fee_pct=0.01,
                        liquidity_score=log_liquidity(scm_volume + 1) + math.log1p(verified_trades) * 0.1,
                        volatility_score=clamp(vol, 0.02, 1.0),
                        sell_reference_price=sell_reference_price,
                        extra={"scm_volume": scm_volume, "verified_trades": verified_trades},
                    )
                )
            cursor = payload.get("cursor") if isinstance(payload, dict) else None
            if not cursor:
                break
        return items

    def fetch_history_via_steam(self, names: List[str]) -> Dict[str, Dict[str, Any]]:
        if not names:
            return {}
        steam = SteamReferenceAdapter(currency="EUR", cash_ratio=self.steam_cash_ratio)
        result: Dict[str, Dict[str, Any]] = {}
        for item in steam.fetch_items(names):
            result[item.name] = {
                "volatility": item.volatility_score,
                "points": item.historical_points,
                "source": item.historical_source or "steam_priceoverview",
                "median_7d": item.sell_reference_price,
                "volume_7d": item.extra.get("volume"),
            }
        return result


class DMarketAdapter:
    name = "DMarket"

    def __init__(self) -> None:
        self.api_key = os.getenv("DMARKET_API_KEY", "").strip()
        self.secret = os.getenv("DMARKET_API_SECRET", "").strip()
        self.base = "https://api.dmarket.com"

    def enabled(self) -> bool:
        return bool(self.api_key and self.secret)

    def _sign_headers(self, method: str, path_with_query: str, body: str = "") -> Dict[str, str]:
        ts = str(int(time.time()))
        payload = method.upper() + path_with_query + body + ts
        secret_bytes = bytes.fromhex(self.secret)
        try:
            from nacl.signing import SigningKey  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("DMarket signing requires pynacl: pip install pynacl") from exc
        signing_key = SigningKey(secret_bytes)
        signature = signing_key.sign(payload.encode("utf-8")).signature.hex()
        return {
            "X-Api-Key": self.api_key,
            "X-Sign-Date": ts,
            "X-Request-Sign": "dmar ed25519 " + signature,
        }

    def _request(self, path: str, params: Dict[str, Any]) -> Any:
        query = urlencode(params, doseq=True)
        path_with_query = path + ("?" + query if query else "")
        headers = self._sign_headers("GET", path_with_query)
        return request_json("GET", self.base + path, params=params, headers=headers, timeout=35, retries=1)

    def fetch(self, limit: int = 100) -> List[MarketItem]:
        if not self.enabled():
            return []
        payload = self._request(
            "/exchange/v1/market/items",
            {
                "gameId": "a8db",
                "currency": "USD",
                "limit": min(max(limit, 1), 100),
                "orderDir": "asc",
                "title": "",
            },
        )
        objects = []
        if isinstance(payload, dict):
            objects = payload.get("objects") or payload.get("items") or payload.get("results") or []
        if not isinstance(objects, list):
            return []
        items: List[MarketItem] = []
        for row in objects:
            title = row.get("title") or row.get("marketHashName") or row.get("itemTitle")
            price = safe_float(row.get("price"))
            if price is None:
                best_offer = row.get("price", {}) if isinstance(row.get("price"), dict) else {}
                price = safe_float(best_offer.get("USD"))
            if not title or not price or price <= 0 or not is_clean_skin_name(title) or listing_has_customizations(row):
                continue
            if price > 10000:
                price = price / 100.0
            qty = int(row.get("amount") or row.get("quantity") or 1)
            ref = safe_float(row.get("suggestedPrice") or row.get("recommendedPrice") or row.get("price"))
            vol_proxy = abs((price - ref) / ref) if ref and ref > 0 else 0.25
            item_id = row.get("itemId") or row.get("item_id") or ""
            items.append(
                MarketItem(
                    market=self.name,
                    name=title,
                    buy_price=price,
                    quantity=max(1, qty),
                    link=f"https://dmarket.com/ingame-items/item-list/csgo-skins?userOfferId={quote(str(item_id))}" if item_id else "https://dmarket.com/",
                    buy_fee_pct=0.0,
                    sell_fee_pct=0.02,
                    withdraw_fee_pct=0.02,
                    liquidity_score=log_liquidity(qty),
                    volatility_score=clamp(vol_proxy, 0.02, 1.0),
                    sell_reference_price=ref or price,
                    extra={"source": "market_items"},
                )
            )
        return items

    def fetch_history(self, names: List[str]) -> Dict[str, Dict[str, Any]]:
        if not self.enabled() or not names:
            return {}
        result: Dict[str, Dict[str, Any]] = {}
        for name in names:
            try:
                payload = self._request("/trade-aggregator/v1/last-sales", {"gameId": "a8db", "title": name, "limit": 20})
            except Exception:
                continue
            sales = []
            if isinstance(payload, dict):
                sales = payload.get("sales") or payload.get("objects") or payload.get("results") or []
            prices: List[float] = []
            for row in sales:
                p = safe_float(row.get("price") or row.get("priceUSD") or row.get("usd"))
                if p and p > 10000:
                    p = p / 100.0
                if p and p > 0:
                    prices.append(p)
            if prices:
                vol, pts = compute_volatility_from_prices(prices)
                result[name] = {"volatility": vol, "points": pts, "source": "dmarket_last_sales"}
        return result


class ROIOptimizer:
    def __init__(
        self,
        budget: float,
        risk_aversion: float = 0.35,
        max_item_share: float = 0.30,
        min_roi_pct: float = 1.0,
        step: float = 1.0,
    ) -> None:
        self.budget = budget
        self.risk_aversion = risk_aversion
        self.max_item_share = max_item_share
        self.min_roi_pct = min_roi_pct
        self.step = step

    def build_opportunities(self, items: List[MarketItem]) -> List[Opportunity]:
        by_name: Dict[str, List[MarketItem]] = {}
        for item in items:
            if item.name:
                by_name.setdefault(item.name, []).append(item)

        consensus_anchor_by_name: Dict[str, Optional[float]] = {
            name: consensus_anchor_for_group(group) for name, group in by_name.items()
        }

        opportunities: List[Opportunity] = []
        for name, group in by_name.items():
            consensus_anchor = consensus_anchor_by_name.get(name)
            for buy_item in group:
                if not buy_item.allow_as_buy:
                    continue
                for sell_item in group:
                    if not sell_item.allow_as_sell:
                        continue
                    if buy_item.market == sell_item.market:
                        continue
                    if sell_item.market == "Skinport" and not sell_item.extra.get("skinport_live_recent_sales_ref"):
                        continue

                    if sell_item.market == "Market.CSGO":
                        current_buy_order = safe_float(sell_item.extra.get("buy_order"))
                        if not current_buy_order or current_buy_order <= 0:
                            continue
                        gross_exit = float(current_buy_order)
                        sell_validated = True
                    else:
                        if sell_item.sell_reference_price is None:
                            continue
                        gross_exit = float(sell_item.sell_reference_price)
                        sell_validated = bool(
                            (sell_item.historical_points and sell_item.historical_points > 0)
                            or (sell_item.weekly_sales_estimate and sell_item.weekly_sales_estimate > 0)
                            or sell_item.extra.get("skinport_live_recent_sales_ref")
                        )

                        # Conservative sanity check:
                        # if the sell-side quote is not validated by history/recent sales and is far above
                        # the cross-market consensus for this exact item, clamp it hard.
                        if consensus_anchor and consensus_anchor > 0:
                            if not sell_validated:
                                hard_cap = consensus_anchor * 1.35
                                gross_exit = min(gross_exit, hard_cap)
                            elif gross_exit > consensus_anchor * 3.0:
                                soft_cap = consensus_anchor * 1.75
                                gross_exit = min(gross_exit, soft_cap)

                    net_exit = gross_exit * (1.0 - sell_item.sell_fee_pct - sell_item.withdraw_fee_pct)
                    unit_cost = buy_item.buy_price * (1.0 + buy_item.buy_fee_pct)
                    if unit_cost <= 0 or net_exit <= 0:
                        continue
                    profit = net_exit - unit_cost
                    roi_pct = (profit / unit_cost) * 100.0
                    liquidity = min(buy_item.liquidity_score, sell_item.liquidity_score)
                    vol = max(buy_item.volatility_score, sell_item.volatility_score)
                    hold_days = max(buy_item.hold_days, sell_item.hold_days)
                    fee_drag = buy_item.buy_fee_pct + sell_item.sell_fee_pct + sell_item.withdraw_fee_pct

                    min_weekly_sales = min(
                        [v for v in [buy_item.weekly_sales_estimate, sell_item.weekly_sales_estimate] if v and v > 0],
                        default=None,
                    )
                    weekly_liquidity_cap = conservative_liquidity_cap(
                        (buy_item.weekly_sales_estimate or 0) * 0.35 if buy_item.weekly_sales_estimate else None,
                        (sell_item.weekly_sales_estimate or 0) * 0.35 if sell_item.weekly_sales_estimate else None,
                    )
                    depth_liquidity_cap = conservative_liquidity_cap(
                        (buy_item.market_depth_estimate or buy_item.quantity or 0) * 0.80,
                        (sell_item.market_depth_estimate or sell_item.quantity or 0) * 0.80,
                    )

                    risk_penalty = (
                        self.risk_aversion * (vol * 12.0)
                        + max(0.0, 2.2 - liquidity) * 2.0
                        + hold_days * 0.4
                        + fee_drag * 100.0 * 0.15
                    )
                    if min_weekly_sales is not None:
                        risk_penalty += max(0.0, 8.0 - min_weekly_sales) * 0.9
                    else:
                        risk_penalty += 1.25

                    risk_adjusted = roi_pct - risk_penalty
                    qty_cap = max(1, min(buy_item.quantity, sell_item.quantity if sell_item.quantity > 0 else buy_item.quantity))
                    qty_budget_cap = max(1, int((self.budget * self.max_item_share) / max(unit_cost, 1e-9)))
                    qty_cap = max(1, min(qty_cap, qty_budget_cap))
                    if depth_liquidity_cap is not None:
                        qty_cap = max(1, min(qty_cap, depth_liquidity_cap))
                    if weekly_liquidity_cap is not None:
                        qty_cap = max(1, min(qty_cap, weekly_liquidity_cap))

                    if risk_adjusted < self.min_roi_pct:
                        continue
                    opportunities.append(
                        Opportunity(
                            item_name=name,
                            buy_market=buy_item.market,
                            sell_market=sell_item.market,
                            buy_link=buy_item.link,
                            sell_link=sell_item.link,
                            unit_cost=unit_cost,
                            unit_net_exit=net_exit,
                            unit_profit=profit,
                            roi_pct=roi_pct,
                            risk_penalty=risk_penalty,
                            risk_adjusted_roi_pct=risk_adjusted,
                            quantity_cap=qty_cap,
                            buy_fee_pct=buy_item.buy_fee_pct,
                            sell_fee_pct=sell_item.sell_fee_pct,
                            withdraw_fee_pct=sell_item.withdraw_fee_pct,
                            liquidity_score=liquidity,
                            volatility_score=vol,
                            hold_days=hold_days,
                            sell_reference_price_used=gross_exit,
                            weekly_sales_limit_used=weekly_liquidity_cap or 0,
                            historical_source=sell_item.historical_source or buy_item.historical_source,
                            historical_points=max(sell_item.historical_points, buy_item.historical_points),
                        )
                    )
        opportunities.sort(key=lambda x: (x.risk_adjusted_roi_pct, x.roi_pct, x.liquidity_score), reverse=True)
        return opportunities

    def optimize(self, opportunities: List[Opportunity]) -> PortfolioResult:
        units = int(self.budget / self.step)
        bundles: List[Tuple[Opportunity, int, int, float]] = []
        for opp in opportunities:
            remaining = max(1, opp.quantity_cap)
            chunk = 1
            while remaining > 0:
                take = min(chunk, remaining)
                cost_units = int(round((opp.unit_cost * take) / self.step))
                if cost_units <= 0:
                    cost_units = 1
                bundles.append((opp, take, cost_units, opp.unit_profit * take))
                remaining -= take
                chunk *= 2

        dp_profit = [-10**18] * (units + 1)
        dp_prev: List[Optional[Tuple[int, int]]] = [None] * (units + 1)
        dp_profit[0] = 0.0

        for bundle_idx, (_, _, cost_units, total_profit) in enumerate(bundles):
            for b in range(units, cost_units - 1, -1):
                prev = dp_profit[b - cost_units]
                if prev <= -10**17:
                    continue
                candidate = prev + total_profit
                if candidate > dp_profit[b]:
                    dp_profit[b] = candidate
                    dp_prev[b] = (bundle_idx, b - cost_units)

        best_budget = max(range(units + 1), key=lambda i: dp_profit[i])
        best_profit = dp_profit[best_budget]
        if best_profit <= 0:
            return PortfolioResult(
                budget=round(self.budget, 2),
                invested=0.0,
                expected_profit=0.0,
                expected_roi_pct=0.0,
                lines=[],
                evaluated_opportunities=len(opportunities),
                notes=[],
            )

        chosen_counts: Dict[Tuple[str, str, str, str, str], Tuple[Opportunity, int]] = {}
        cursor = best_budget
        while cursor > 0 and dp_prev[cursor] is not None:
            bundle_idx, prev_cursor = dp_prev[cursor]
            opp, qty, _, _ = bundles[bundle_idx]
            key = (opp.item_name, opp.buy_market, opp.sell_market, opp.buy_link, opp.sell_link)
            if key in chosen_counts:
                existing_opp, existing_qty = chosen_counts[key]
                chosen_counts[key] = (existing_opp, existing_qty + qty)
            else:
                chosen_counts[key] = (opp, qty)
            cursor = prev_cursor

        merged = list(chosen_counts.values())
        merged.sort(key=lambda pair: pair[0].risk_adjusted_roi_pct, reverse=True)

        lines: List[PortfolioLine] = []
        invested = 0.0
        total_profit = 0.0
        for opp, qty in merged:
            invested += opp.unit_cost * qty
            total_profit += opp.unit_profit * qty
            lines.append(
                PortfolioLine(
                    path=[opp.buy_link, opp.sell_link, opp.buy_market, opp.sell_market, qty],
                    buy_link=opp.buy_link,
                    sell_link=opp.sell_link,
                    unit_cost=round(opp.unit_cost, 2),
                    unit_net_exit=round(opp.unit_net_exit, 2),
                    unit_profit=round(opp.unit_profit, 2),
                    quantity=qty,
                    expected_roi_pct=round(opp.roi_pct, 2),
                    risk_adjusted_roi_pct=round(opp.risk_adjusted_roi_pct, 2),
                    buy_market=opp.buy_market,
                    sell_market=opp.sell_market,
                    item_name=opp.item_name,
                    sell_reference_price_used=round(opp.sell_reference_price_used, 2),
                    weekly_sales_limit_used=opp.weekly_sales_limit_used,
                    historical_source=opp.historical_source,
                    historical_points=opp.historical_points,
                )
            )
        portfolio_roi = (total_profit / invested * 100.0) if invested > 0 else 0.0
        return PortfolioResult(
            budget=round(self.budget, 2),
            invested=round(invested, 2),
            expected_profit=round(total_profit, 2),
            expected_roi_pct=round(portfolio_roi, 2),
            lines=lines,
            evaluated_opportunities=len(opportunities),
            notes=[],
        )


def top_unique_names(items: List[MarketItem], limit: int) -> List[str]:
    seen: set[str] = set()
    ordered = sorted(items, key=lambda i: (i.liquidity_score, -i.buy_price), reverse=True)
    names: List[str] = []
    for item in ordered:
        if item.name not in seen:
            seen.add(item.name)
            names.append(item.name)
        if len(names) >= limit:
            break
    return names


def select_skinport_live_targets(items: List[MarketItem], limit: int) -> List[str]:
    by_name: Dict[str, List[MarketItem]] = {}
    for item in items:
        if item.name:
            by_name.setdefault(item.name, []).append(item)

    ranked: List[Tuple[float, str]] = []
    for name, group in by_name.items():
        has_skinport = any(x.market == "Skinport" for x in group)
        has_alt_buy = any(x.market != "Skinport" and x.allow_as_buy for x in group)
        if not has_skinport or not has_alt_buy:
            continue
        score = max((x.liquidity_score for x in group), default=0.0) + (len({x.market for x in group}) * 0.5)
        ranked.append((score, name))
    ranked.sort(reverse=True)
    return [name for _, name in ranked[:limit]]




def apply_skinport_live_sales(
    items: List[MarketItem],
    *,
    seconds: int,
    currency: str,
    locale: str = "en",
    target_limit: int = 150,
    min_samples: int = 2,
) -> List[str]:
    notes: List[str] = []
    if seconds <= 0:
        notes.append(
            "Skinport sell-side remains disabled without live sold events: the public HTTP API exposes /v1/items and aggregated /v1/sales/history, "
            "but not a per-item feed of recent closed sales."
        )
        return notes

    target_names = select_skinport_live_targets(items, target_limit)
    if not target_names:
        notes.append("Skinport live sales skipped: no overlapping Skinport sell targets were found.")
        return notes

    try:
        from skinport import SaleFeed  # type: ignore
    except Exception:
        notes.append(
            "Skinport live sales skipped: install optional package 'skinport' (pip install skinport) to consume the live sold-event feed. "
            "Until then Skinport is treated as buy-side only."
        )
        return notes

    target_set = set(target_names)
    sales_by_name: Dict[str, List[float]] = {}
    sold_events = 0
    matched_sales = 0
    errors: List[str] = []
    connect_error: Optional[str] = None

    def normalize_sale_price(raw: Any) -> Optional[float]:
        if raw is None:
            return None
        if isinstance(raw, int):
            return raw / 100.0
        if isinstance(raw, str) and raw.strip().isdigit():
            return int(raw.strip()) / 100.0
        parsed = safe_float(raw)
        if parsed is None:
            return None
        if parsed > 10000:
            return parsed / 100.0
        return parsed

    feed = SaleFeed(app_id=730, currency=currency, locale=locale)

    @feed.on_event
    def _handle(data: Any) -> None:
        nonlocal sold_events, matched_sales
        try:
            if not isinstance(data, dict) or data.get("eventType") != "sold":
                return
            sold_events += 1
            for sale in data.get("sales") or []:
                if not isinstance(sale, dict):
                    continue
                name = sale.get("marketHashName") or sale.get("market_hash_name")
                if not name or name not in target_set:
                    continue
                price = normalize_sale_price(sale.get("salePrice") or sale.get("sale_price"))
                if price is None or price <= 0:
                    continue
                sales_by_name.setdefault(name, []).append(price)
                if len(sales_by_name[name]) > 40:
                    sales_by_name[name] = sales_by_name[name][-40:]
                matched_sales += 1
        except Exception as exc:  # pragma: no cover
            errors.append(str(exc))

    def _connect_safe() -> None:
        nonlocal connect_error
        try:
            feed.connect()
        except Exception as exc:  # pragma: no cover
            msg = str(exc).strip() or exc.__class__.__name__
            lowered = msg.lower()
            if "403" in msg or "forbidden" in lowered or "cloudflare" in lowered or "blocked" in lowered:
                connect_error = (
                    "Skinport live sales unavailable: websocket blocked by Cloudflare/403 from this IP; "
                    "Skinport sell-side stays disabled and the optimizer falls back to buy-side only."
                )
            else:
                connect_error = f"Skinport live sales unavailable: {msg}. Skinport sell-side stays disabled."

    thread = threading.Thread(target=_connect_safe, daemon=True)
    thread.start()
    time.sleep(seconds)

    disconnected = False
    for obj in (feed, getattr(feed, "socket", None), getattr(feed, "client", None)):
        if obj is None:
            continue
        for attr in ("disconnect", "close", "stop"):
            fn = getattr(obj, attr, None)
            if callable(fn):
                try:
                    fn()
                    disconnected = True
                    break
                except Exception:
                    pass
        if disconnected:
            break
    thread.join(timeout=2.0)

    if connect_error and matched_sales == 0:
        notes.append(connect_error)
        if errors:
            notes.append(f"Skinport live sales parser warnings: {errors[:3]}")
        return notes

    updated = 0
    suspicious = 0
    for item in items:
        if item.market != "Skinport":
            continue
        recent_prices = sales_by_name.get(item.name) or []
        if len(recent_prices) < min_samples:
            continue
        recent_ref, raw_points, removed = robust_recent_sales_reference(recent_prices)
        if recent_ref is None or recent_ref <= 0:
            continue

        valid_samples = max(0, raw_points - removed)
        market_anchor = market_buy_anchor_for_name(items, item.name, exclude_market="Skinport")
        if market_anchor and market_anchor > 0:
            # Hard anti-spike guard: if closed-sale reference is far above the broader market and
            # only lightly sampled, treat it as a probable throwaway sale and do not enable sell-side.
            if recent_ref > market_anchor * 1.50 and valid_samples < 5:
                suspicious += 1
                continue
            if recent_ref > market_anchor * 2.00:
                suspicious += 1
                recent_ref = market_anchor * 1.35

        item.sell_reference_price = recent_ref
        item.allow_as_sell = True
        item.historical_source = "skinport_live_sales"
        item.historical_points = max(item.historical_points, raw_points)
        item.history_raw_points = max(item.history_raw_points, raw_points)
        item.history_outliers_removed = max(item.history_outliers_removed, removed)
        item.extra["skinport_live_recent_sales_ref"] = recent_ref
        item.extra["skinport_live_recent_sales_samples"] = valid_samples
        item.extra["skinport_sell_validation"] = "recent_closed_sales"
        if market_anchor and market_anchor > 0:
            item.extra["skinport_market_anchor"] = market_anchor
        updated += 1

    if updated:
        notes.append(
            f"Skinport live sales applied to {updated} items from {matched_sales} matched sold events over ~{seconds}s. "
            f"Sell-side now uses recent closed sales only; suspicious spikes rejected/clamped for {suspicious} items."
        )
    else:
        if connect_error:
            notes.append(connect_error)
        else:
            notes.append(
                f"Skinport live sales observed {sold_events} sold events and {matched_sales} matched tracked names, "
                f"but no item produced enough non-spike samples to enable sell-side (min_samples={min_samples})."
            )
    if errors:
        notes.append(f"Skinport live sales parser warnings: {errors[:3]}")
    return notes


def collect_items(
    include_skinport: bool,
    include_marketcsgo: bool,
    include_waxpeer: bool,
    include_csfloat: bool,
    include_dmarket: bool,
    include_steam: bool,
    *,
    csfloat_pages: int,
    currency: str,
    dmarket_limit: int,
    steam_sample: int,
    skinport_sell_fee_pct: float,
    skinport_high_tier_sell_fee_pct: float,
    skinport_high_tier_threshold: float,
    skinport_withdraw_fee_pct: float,
    marketcsgo_sell_fee_pct: float,
    marketcsgo_withdraw_fee_pct: float,
    waxpeer_sell_fee_pct: float,
    waxpeer_withdraw_fee_pct: float,
    steam_sell_fee_pct: float,
    steam_cash_ratio: float,
) -> Tuple[List[MarketItem], List[str]]:
    items: List[MarketItem] = []
    notes: List[str] = []

    if include_skinport:
        try:
            fetched = SkinportAdapter(
                currency=currency,
                sell_fee_pct=skinport_sell_fee_pct,
                high_tier_sell_fee_pct=skinport_high_tier_sell_fee_pct,
                high_tier_threshold=skinport_high_tier_threshold,
                withdraw_fee_pct=skinport_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            notes.append(
                f"Skinport: fetched {len(fetched)} items using /v1/items. "
                f"Buy side uses the lowest open listing (min_price). Fees assumed: buy=0.00%, "
                f"sell={skinport_sell_fee_pct:.2%} standard, {skinport_high_tier_sell_fee_pct:.2%} above "
                f"{skinport_high_tier_threshold:.2f} {currency}, withdraw={skinport_withdraw_fee_pct:.2%}. "
                "Sell side stays disabled until recent closed sales are validated from the live sold feed."
            )
        except Exception as exc:
            notes.append(f"Skinport fetch failed: {exc}")

    if include_marketcsgo:
        try:
            fetched = MarketCSGOAdapter(
                currency=currency,
                sell_fee_pct=marketcsgo_sell_fee_pct,
                withdraw_fee_pct=marketcsgo_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            instant_sell_enabled = sum(1 for x in fetched if x.allow_as_sell and (x.sell_reference_price or 0) > 0)
            notes.append(
                f"Market.CSGO: fetched {len(fetched)} items, instant-sell enabled for {instant_sell_enabled}. "
                f"Sell side uses buy_order only; fees assumed: sell={marketcsgo_sell_fee_pct:.2%}, withdraw={marketcsgo_withdraw_fee_pct:.2%}."
            )
        except Exception as exc:
            notes.append(f"Market.CSGO fetch failed: {exc}")

    if include_waxpeer:
        try:
            fetched = WaxpeerAdapter(
                currency=currency,
                allow_as_sell=False,
                sell_fee_pct=waxpeer_sell_fee_pct,
                withdraw_fee_pct=waxpeer_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            notes.append(
                f"Waxpeer: fetched {len(fetched)} items from /v1/prices/snapshot. "
                f"Configured as buy-side only because the snapshot feed exposes lowest listing prices but not a reliable instant-sell bid. "
                f"Fees assumed: sell={waxpeer_sell_fee_pct:.2%}, withdraw={waxpeer_withdraw_fee_pct:.2%}."
            )
        except Exception as exc:
            hint = " Add WAXPEER_API_KEY if the public snapshot endpoint is restricted for your IP/account."
            notes.append(f"Waxpeer fetch failed: {exc}.{hint}")

    if include_csfloat:
        try:
            fetched = CSFloatAdapter(pages=csfloat_pages, steam_cash_ratio=steam_cash_ratio).fetch()
            items.extend(fetched)
            notes.append(f"CSFloat: fetched {len(fetched)} listings.")
        except Exception as exc:
            hint = " Add CSFLOAT_API_KEY if the endpoint requires auth for your account/IP."
            notes.append(f"CSFloat fetch failed: {exc}.{hint}")

    if include_dmarket:
        try:
            adapter = DMarketAdapter()
            if not adapter.enabled():
                notes.append("DMarket skipped: set DMARKET_API_KEY and DMARKET_API_SECRET to enable it.")
            else:
                fetched = adapter.fetch(limit=dmarket_limit)
                items.extend(fetched)
                notes.append(f"DMarket: fetched {len(fetched)} items.")
        except Exception as exc:
            notes.append(f"DMarket fetch failed: {exc}")


    prefiltered_total = len(items)
    items = [item for item in items if is_clean_market_item(item)]
    filtered_out = prefiltered_total - len(items)
    notes.append(
        "Clean-skins-only filter enabled: only base weapon/knife/glove skins are kept; "
        "Souvenir, stickers, charms, patches, agents, cases, capsules and other non-skin/customized listings are excluded."
    )
    if filtered_out > 0:
        notes.append(f"Clean-skins-only filter removed {filtered_out} items after fetch as a final safety pass.")

    if include_steam and items:
        try:
            seed_names = top_unique_names([x for x in items if x.allow_as_buy], steam_sample)
            steam_items = SteamReferenceAdapter(
                currency=currency,
                steam_sell_fee_pct=steam_sell_fee_pct,
                cash_ratio=steam_cash_ratio,
            ).fetch_items(seed_names)
            items.extend(steam_items)
            notes.append(
                f"Steam: fetched {len(steam_items)} sell-reference items from {len(seed_names)} names. "
                f"Assumptions: sell_fee={steam_sell_fee_pct:.2%}, wallet_cash_ratio={steam_cash_ratio:.2f}."
            )
        except Exception as exc:
            notes.append(f"Steam fetch failed: {exc}")

    return items, notes


def conservative_price_override(current: Optional[float], candidate: Optional[float]) -> Optional[float]:
    if candidate is None or candidate <= 0:
        return current
    if current is None or current <= 0:
        return candidate
    return min(current, candidate)


def enrich_with_history(items: List[MarketItem], history_sample: int, currency: str) -> List[str]:
    notes: List[str] = []
    by_market: Dict[str, List[MarketItem]] = {}
    for item in items:
        by_market.setdefault(item.market, []).append(item)

    for market, group in by_market.items():
        sample_names = [x.name for x in sorted(group, key=lambda i: i.liquidity_score, reverse=True)[:history_sample]]
        if market == "Skinport":
            try:
                all_names = [x.name for x in group if x.name]
                history: Dict[str, Dict[str, Any]] = {}
                chunk_size = 100
                adapter = SkinportAdapter(currency=currency)
                for idx in range(0, len(all_names), chunk_size):
                    history.update(adapter.fetch_history(all_names[idx: idx + chunk_size]))
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("median_7d"):
                            item.extra["skinport_history_median_7d"] = h["median_7d"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(
                    f"Skinport history applied to {applied} items. "
                    "History updates volatility and weekly liquidity only; it does not set the Skinport sell price."
                )
            except Exception as exc:
                notes.append(f"Skinport history failed: {exc}")
        elif market == "Market.CSGO":
            try:
                history = MarketCSGOAdapter(currency=currency).fetch_history(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(
                    "Market.CSGO history applied to "
                    f"{applied} items. History updates volatility and weekly liquidity only; "
                    "instant-sell exit is always taken from the current buy_order."
                )
            except Exception as exc:
                notes.append(f"Market.CSGO history failed: {exc}")
        elif market == "CSFloat":
            try:
                history = CSFloatAdapter().fetch_history_via_steam(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("median_7d"):
                            item.sell_reference_price = conservative_price_override(item.sell_reference_price, h["median_7d"])
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                            item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                    else:
                        item.historical_source = item.historical_source or "proxy_from_scm_reference"
                notes.append(
                    f"CSFloat history applied to {applied} items via Steam. "
                    f"Fallback proxy used for {max(0, len(group) - applied)} items. Conservative price override is lower-only."
                )
            except Exception as exc:
                notes.append(f"CSFloat history failed: {exc}")
        elif market == "DMarket":
            try:
                history = DMarketAdapter().fetch_history(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(f"DMarket history applied to {applied} items. Weekly-sales-aware liquidity is used where history is available.")
            except Exception as exc:
                notes.append(f"DMarket history failed: {exc}")
        elif market == "Waxpeer":
            notes.append(
                "Waxpeer history skipped: the public snapshot feed is current-price only. Liquidity still uses current market depth, but weekly sales are unavailable on this adapter."
            )
        elif market == "Steam":
            notes.append(
                f"Steam history already embedded for {sum(1 for x in group if x.historical_points)} items; "
                f"remaining items use priceoverview-only references."
            )
    return notes


def serialize_result(result: PortfolioResult) -> Dict[str, Any]:
    items = []
    detailed = []
    for line in result.lines:
        items.append(line.path)
        detailed.append(
            {
                "path": line.path,
                "item_name": line.item_name,
                "buy_link": line.buy_link,
                "sell_link": line.sell_link,
                "buy_market": line.buy_market,
                "sell_market": line.sell_market,
                "quantity": line.quantity,
                "unit_cost": round(line.unit_cost, 2),
                "unit_net_exit": round(line.unit_net_exit, 2),
                "sell_reference_price_used": round(line.sell_reference_price_used, 2),
                "unit_profit": round(line.unit_profit, 2),
                "expected_roi_pct": round(line.expected_roi_pct, 2),
                "risk_adjusted_roi_pct": round(line.risk_adjusted_roi_pct, 2),
                "weekly_sales_limit_used": line.weekly_sales_limit_used,
                "historical_source": line.historical_source,
                "historical_points": line.historical_points,
            }
        )
    return {
        "budget": result.budget,
        "invested": result.invested,
        "expected_profit": result.expected_profit,
        "expected_roi_pct": result.expected_roi_pct,
        "evaluated_opportunities": result.evaluated_opportunities,
        "market_counts": result.market_counts,
        "overlap_stats": result.overlap_stats,
        "items": items,
        "detailed": detailed,
        "notes": result.notes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize CS2 skin buy/sell paths for expected ROI.")
    parser.add_argument("budget", type=float, help="Budget in the chosen currency, e.g. 500")
    parser.add_argument("--currency", default="EUR", help="Preferred currency for public-market adapters. Default: EUR")
    parser.add_argument("--risk-aversion", type=float, default=0.35, help="0..1+; higher = more conservative")
    parser.add_argument("--max-item-share", type=float, default=0.30, help="Max portfolio share per item, 0..1")
    parser.add_argument("--min-roi", type=float, default=1.0, help="Minimum risk-adjusted ROI percent")
    parser.add_argument("--step", type=float, default=1.0, help="Knapsack budget granularity")
    parser.add_argument("--skinport", action="store_true", help="Include Skinport")
    parser.add_argument("--marketcsgo", action="store_true", help="Include Market.CSGO public JSON feeds")
    parser.add_argument("--waxpeer", action="store_true", help="Include Waxpeer price snapshot market feed (may require WAXPEER_API_KEY)")
    parser.add_argument("--steam", action="store_true", help="Include Steam sell-reference market (rate-limited, unofficial)")
    parser.add_argument("--csfloat", action="store_true", help="Include CSFloat (may require CSFLOAT_API_KEY)")
    parser.add_argument("--dmarket", action="store_true", help="Include DMarket if API keys are present")
    parser.add_argument("--csfloat-pages", type=int, default=3, help="How many CSFloat pages to fetch")
    parser.add_argument("--dmarket-limit", type=int, default=100, help="How many DMarket listings to fetch")
    parser.add_argument("--history-sample", type=int, default=120, help="How many top non-Skinport names to validate with short history where per-item history is expensive")
    parser.add_argument("--skinport-live-sales-seconds", type=int, default=0, help="Optional: listen to Skinport live sold events for N seconds and derive a real sell reference from recent purchases (requires pip install skinport)")
    parser.add_argument("--skinport-live-sales-targets", type=int, default=150, help="How many overlapping item names to track on the Skinport live sale feed")
    parser.add_argument("--skinport-live-sales-min-samples", type=int, default=2, help="Minimum number of recent sold events required before overriding the Skinport sell reference")
    parser.add_argument("--steam-sample", type=int, default=60, help="How many top names to query on Steam when enabled")
    parser.add_argument("--skinport-sell-fee-pct", type=float, default=0.06, help="Skinport standard public sell fee")
    parser.add_argument("--skinport-high-tier-sell-fee-pct", type=float, default=0.06, help="Skinport high-tier public sell fee")
    parser.add_argument("--skinport-high-tier-threshold", type=float, default=1000.0, help="Skinport high-tier threshold in the selected currency")
    parser.add_argument("--skinport-withdraw-fee-pct", type=float, default=0.00, help="Skinport payout/withdraw fee")
    parser.add_argument("--marketcsgo-sell-fee-pct", type=float, default=0.02, help="Assumed Market.CSGO sale fee")
    parser.add_argument("--marketcsgo-withdraw-fee-pct", type=float, default=0.00, help="Assumed Market.CSGO withdraw fee")
    parser.add_argument("--waxpeer-sell-fee-pct", type=float, default=0.05, help="Assumed Waxpeer sale fee if you later enable sell-side manually")
    parser.add_argument("--waxpeer-withdraw-fee-pct", type=float, default=0.00, help="Assumed Waxpeer withdraw fee")
    parser.add_argument("--steam-sell-fee-pct", type=float, default=0.15, help="Assumed Steam sell fee")
    parser.add_argument("--steam-cash-ratio", type=float, default=0.72, help="Steam wallet to cash haircut ratio")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    explicit = any([args.skinport, args.marketcsgo, args.waxpeer, args.steam, args.csfloat, args.dmarket])
    include_skinport = args.skinport or not explicit
    include_marketcsgo = args.marketcsgo or not explicit
    include_waxpeer = args.waxpeer
    include_steam = args.steam
    include_csfloat = args.csfloat
    include_dmarket = args.dmarket

    items, notes = collect_items(
        include_skinport,
        include_marketcsgo,
        include_waxpeer,
        include_csfloat,
        include_dmarket,
        include_steam,
        csfloat_pages=args.csfloat_pages,
        currency=args.currency,
        dmarket_limit=args.dmarket_limit,
        steam_sample=args.steam_sample,
        skinport_sell_fee_pct=args.skinport_sell_fee_pct,
        skinport_high_tier_sell_fee_pct=args.skinport_high_tier_sell_fee_pct,
        skinport_high_tier_threshold=args.skinport_high_tier_threshold,
        skinport_withdraw_fee_pct=args.skinport_withdraw_fee_pct,
        marketcsgo_sell_fee_pct=args.marketcsgo_sell_fee_pct,
        marketcsgo_withdraw_fee_pct=args.marketcsgo_withdraw_fee_pct,
        waxpeer_sell_fee_pct=args.waxpeer_sell_fee_pct,
        waxpeer_withdraw_fee_pct=args.waxpeer_withdraw_fee_pct,
        steam_sell_fee_pct=args.steam_sell_fee_pct,
        steam_cash_ratio=args.steam_cash_ratio,
    )
    if not items:
        print(json.dumps({"error": "No market data fetched.", "notes": notes}, ensure_ascii=False, indent=2))
        return 1

    notes.extend(
        apply_skinport_live_sales(
            items,
            seconds=args.skinport_live_sales_seconds,
            currency=args.currency,
            target_limit=args.skinport_live_sales_targets,
            min_samples=args.skinport_live_sales_min_samples,
        )
    )
    notes.extend(enrich_with_history(items, args.history_sample, args.currency))
    market_counts = summarize_market_counts(items)
    overlap_stats = build_overlap_stats(items)

    optimizer = ROIOptimizer(
        budget=args.budget,
        risk_aversion=args.risk_aversion,
        max_item_share=args.max_item_share,
        min_roi_pct=args.min_roi,
        step=args.step,
    )
    opportunities = optimizer.build_opportunities(items)
    result = optimizer.optimize(opportunities)
    result.notes = notes
    result.market_counts = market_counts
    result.overlap_stats = overlap_stats
    payload = serialize_result(result)
    print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
