from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.net.proxy import proxy_manager


class HTTPError(RuntimeError):
    pass


DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/135.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

SESSION = requests.Session()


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
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)

    for attempt in range(retries + 1):
        proxy_url = proxy_manager.get()
        proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None

        try:
            resp = SESSION.request(
                method, url, params=params, json=json, headers=merged,
                timeout=timeout, proxies=proxies,
            )
            if resp.status_code >= 400:
                if proxy_url and resp.status_code in (403, 429, 407):
                    proxy_manager.mark_bad(proxy_url)
                raise HTTPError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            try:
                return resp.json()
            except ValueError:
                text = resp.text
                try:
                    return json.loads(text)
                except json.JSONDecodeError as exc:
                    raise HTTPError(f"Invalid JSON: {resp.text[:200]}") from exc
        except requests.ConnectionError as e:
            if proxy_url:
                proxy_manager.mark_bad(proxy_url)
            last_err = e
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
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


def filter_outliers(vals: List[float]) -> Tuple[List[float], int]:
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
    prices = [to_float(l.get(price_field)) for l in listings]
    prices = [p for p in prices if p and p > 0]
    if not prices:
        return None
    min_p = min(prices)
    med = median(prices)
    if med is None:
        return min_p
    if min_p < med * 0.5:
        return med * 0.85
    return min_p


def price_ref_sell(history: List[float], suggested: Optional[float] = None) -> Optional[float]:
    if not history:
        return suggested
    filtered, _ = filter_outliers(history)
    if not filtered:
        return suggested
    ref = median(filtered)
    if ref is None:
        return suggested
    if suggested and suggested > 0:
        ratio = ref / suggested
        if ratio < 0.6 or ratio > 1.5:
            return suggested * 0.9 if ratio > 1.5 else suggested * 1.1
    return ref
