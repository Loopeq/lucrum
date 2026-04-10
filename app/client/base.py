from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/135.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
})


class HTTPError(RuntimeError):
    pass


def request(
    method: str,
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 30,
    retries: int = 2,
) -> Any:
    last_err: Optional[Exception] = None
    merged = dict(SESSION.headers)
    if headers:
        merged.update(headers)

    for attempt in range(retries + 1):
        try:
            resp = SESSION.request(method, url, params=params, json=json, headers=merged, timeout=timeout)
            if resp.status_code >= 400:
                raise HTTPError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            return resp.json()
        except (requests.RequestException, HTTPError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
    raise last_err or HTTPError("Unknown error")


def to_float(v: Any) -> Optional[float]:
    try:
        if isinstance(v, str):
            v = v.strip().replace(",", "")
        return float(v) if v else None
    except (TypeError, ValueError):
        return None


def median(vals: List[float]) -> Optional[float]:
    clean = sorted(x for x in vals if x and x > 0)
    if not clean:
        return None
    n = len(clean)
    return clean[n // 2] if n % 2 == 1 else (clean[n // 2 - 1] + clean[n // 2]) / 2


def avg(vals: List[float]) -> Optional[float]:
    clean = [x for x in vals if x and x > 0]
    return sum(clean) / len(clean) if clean else None


def outliers_mask(vals: List[float], threshold: float = 2.0) -> List[bool]:
    """Return mask where True = keep, False = outlier. Uses IQR method."""
    clean = [x for x in vals if x and x > 0]
    if len(clean) < 4:
        return [True] * len(vals)
    
    q1, q3 = median(clean[:len(clean)//2]), median(clean[len(clean)//2 + (len(clean) % 2):])
    if q1 is None or q3 is None:
        return [True] * len(vals)
    iqr = q3 - q1
    lo, hi = q1 - threshold * iqr, q3 + threshold * iqr
    return [lo <= x <= hi for x in vals]


def filter_outliers(vals: List[float]) -> Tuple[List[float], int]:
    """Filter outliers and return (filtered, removed_count)."""
    clean = [x for x in vals if x and x > 0]
    if len(clean) < 4:
        return clean, 0
    q1 = median(clean[:len(clean)//2]) or 0
    q3 = median(clean[len(clean)//2 + 1:]) or 0
    iqr = max(q3 - q1, 0.01)
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    filtered = [x for x in clean if lo <= x <= hi]
    return filtered or clean, len(clean) - len(filtered)


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def price_ref_buy(listings: List[Dict[str, Any]], price_field: str = "price") -> Optional[float]:
    """Get min price from listings, with sanity check against median."""
    prices = [to_float(l.get(price_field)) for l in listings]
    prices = [p for p in prices if p and p > 0]
    if not prices:
        return None
    
    min_p = min(prices)
    med = median(prices)
    
    if med is None:
        return min_p
    
    # Reject if min is suspiciously low vs median (possible spoof)
    if min_p < med * 0.5:
        return med * 0.85  # fallback to conservative estimate
    
    return min_p


def price_ref_sell(history: List[float], suggested: Optional[float] = None) -> Optional[float]:
    """Get sell reference from recent sales, validated against suggested price."""
    if not history:
        return suggested
    
    filtered, removed = filter_outliers(history)
    if not filtered:
        return suggested
    
    # Use median of recent sales
    ref = median(filtered)
    
    if ref is None:
        return suggested
    
    # Sanity check: if ref deviates too much from suggested price, prefer suggested
    if suggested and suggested > 0:
        ratio = ref / suggested
        if ratio < 0.6 or ratio > 1.5:
            # Fall back to suggested, but adjust toward ref slightly
            return suggested * 0.9 if ratio > 1.5 else suggested * 1.1
    
    return ref
