from __future__ import annotations

import hashlib
import json as jsonlib
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode, urlparse

import requests

from app.core.config import settings
from app.infrastructure.network.proxy import proxy_manager


class HTTPError(RuntimeError):
    pass


DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/135.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

SESSION = requests.Session()
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
MEMORY_CACHE: Dict[str, Tuple[float, Any]] = {}
SKINPORT_CACHE_TTLS = {
    "/v1/items": lambda: settings.skinport_items_cache_ttl_sec,
    "/v1/sales/history": lambda: settings.skinport_sales_history_cache_ttl_sec,
    "/v1/sales/out-of-stock": lambda: settings.skinport_out_of_stock_cache_ttl_sec,
}


def _cache_root() -> Path:
    cache_dir = Path(settings.http_cache_dir)
    if not cache_dir.is_absolute():
        cache_dir = WORKSPACE_ROOT / cache_dir
    return cache_dir


def _cache_key(method: str, url: str, params: Optional[Dict[str, Any]]) -> str:
    normalized_params = urlencode(sorted((params or {}).items()), doseq=True)
    raw = f"{method.upper()}::{url}::{normalized_params}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_path(key: str) -> Path:
    return _cache_root() / f"{key}.json"


def _read_cache(key: str) -> Optional[Tuple[float, Any]]:
    cached = MEMORY_CACHE.get(key)
    if cached is not None:
        return cached

    path = _cache_path(key)
    if not path.exists():
        return None

    try:
        payload = jsonlib.loads(path.read_text(encoding="utf-8"))
    except (OSError, jsonlib.JSONDecodeError):
        return None

    if not isinstance(payload, dict) or "fetched_at" not in payload or "data" not in payload:
        return None

    fetched_at = float(payload["fetched_at"])
    data = payload["data"]
    MEMORY_CACHE[key] = (fetched_at, data)
    return fetched_at, data


def _read_fresh_cache(key: str, ttl_sec: int) -> Optional[Any]:
    cached = _read_cache(key)
    if cached is None:
        return None

    fetched_at, data = cached
    if time.time() - fetched_at <= ttl_sec:
        return data
    return None


def _write_cache(key: str, data: Any) -> None:
    fetched_at = time.time()
    MEMORY_CACHE[key] = (fetched_at, data)

    path = _cache_path(key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(jsonlib.dumps({"fetched_at": fetched_at, "data": data}), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        return


def _skinport_cache_ttl(method: str, url: str) -> Optional[int]:
    if method.upper() != "GET":
        return None

    parsed = urlparse(url)
    if parsed.netloc != "api.skinport.com":
        return None

    ttl_factory = SKINPORT_CACHE_TTLS.get(parsed.path)
    return ttl_factory() if ttl_factory else None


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

    cache_ttl = _skinport_cache_ttl(method, url)
    cache_key = _cache_key(method, url, params) if cache_ttl else None
    stale_cache = _read_cache(cache_key) if cache_key else None
    if cache_key and cache_ttl:
        fresh_cache = _read_fresh_cache(cache_key, cache_ttl)
        if fresh_cache is not None:
            return fresh_cache

    parsed_url = urlparse(url)
    if parsed_url.netloc == "api.skinport.com":
        merged.setdefault("Accept-Encoding", "br")

    effective_retries = 0 if cache_key and stale_cache is not None else retries

    for attempt in range(effective_retries + 1):
        proxy_url = proxy_manager.get_sync()
        proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None

        try:
            resp = SESSION.request(
                method, url, params=params, json=json, headers=merged,
                timeout=timeout, proxies=proxies,
            )
            if resp.status_code >= 400:
                if proxy_url and resp.status_code in (403, 429, 407):
                    proxy_manager.mark_bad_sync(proxy_url)
                if resp.status_code == 429:
                    if stale_cache is not None:
                        return stale_cache[1]
                    raise HTTPError(f"HTTP 429: {resp.text[:200]}")
                raise HTTPError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            try:
                data = resp.json()
            except ValueError:
                text = resp.text
                try:
                    data = jsonlib.loads(text)
                except jsonlib.JSONDecodeError as exc:
                    raise HTTPError(f"Invalid JSON: {resp.text[:200]}") from exc
            if cache_key:
                _write_cache(cache_key, data)
            return data
        except requests.ConnectionError as e:
            if proxy_url:
                proxy_manager.mark_bad_sync(proxy_url)
            last_err = e
            if attempt < effective_retries:
                time.sleep(0.5 * (attempt + 1))
        except (requests.RequestException, HTTPError) as e:
            last_err = e
            if attempt < effective_retries:
                time.sleep(1.0 * (attempt + 1))

    if stale_cache is not None:
        return stale_cache[1]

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
