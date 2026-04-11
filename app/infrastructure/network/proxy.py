from __future__ import annotations

import os
import time
import threading
from typing import List, Optional

import requests


class ProxyManager:
    """Round-robin proxy rotation with failure tracking."""

    def __init__(self) -> None:
        self._proxies: List[str] = []
        self._bad: set[str] = set()
        self._index = 0
        self._lock = threading.Lock()
        self._last_refresh = 0.0
        self._refresh_interval = 300.0

    def load_from_env(self) -> bool:
        proxy_list = os.getenv("LUCRUM_PROXY_LIST", os.getenv("PROXY_LIST", "")).strip()
        if proxy_list:
            self._proxies = [p.strip() for p in proxy_list.split(",") if p.strip()]
            self._bad.clear()
            return bool(self._proxies)

        user = os.getenv("LUCRUM_WEBSHARE_PROXY_USER", os.getenv("WEBSHARE_PROXY_USER", "")).strip()
        password = os.getenv("LUCRUM_WEBSHARE_PROXY_PASS", os.getenv("WEBSHARE_PROXY_PASS", "")).strip()
        if not user or not password:
            return False

        proxy_base = f"http://{user}:{password}@proxy.webshare.io:80"
        self._proxies = [proxy_base]
        self._bad.clear()
        return True

    def load_from_file(self, path: str = "proxies.txt") -> bool:
        if not os.path.exists(path):
            return False
        with open(path) as f:
            lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        if not lines:
            return False
        self._proxies = lines
        self._bad.clear()
        return True

    def load_from_webshare_api(self, api_key: Optional[str] = None) -> bool:
        key = api_key or os.getenv("LUCRUM_WEBSHARE_API_KEY", os.getenv("WEBSHARE_API_KEY", "")).strip()
        if not key:
            return False
        try:
            resp = requests.get(
                "https://proxy.webshare.io/api/v2/proxy/list/download/-/any_country_code/direct/-/",
                headers={"Authorization": f"Token {key}"},
                timeout=15,
            )
            if resp.status_code != 200:
                return False
            lines = [line.strip() for line in resp.text.strip().splitlines() if line.strip() and not line.startswith("#")]
            if not lines:
                return False
            self._proxies = lines
            self._bad.clear()
            return True
        except Exception:
            return False

    def get(self) -> Optional[str]:
        now = time.time()
        if now - self._last_refresh > self._refresh_interval:
            self.refresh()
        with self._lock:
            if not self._proxies:
                return None
            for _ in range(len(self._proxies)):
                proxy = self._proxies[self._index % len(self._proxies)]
                self._index += 1
                if proxy not in self._bad:
                    return proxy
            self._bad.clear()
            proxy = self._proxies[self._index % len(self._proxies)]
            self._index += 1
            return proxy

    def mark_bad(self, proxy: str) -> None:
        with self._lock:
            self._bad.add(proxy)

    def refresh(self) -> None:
        self._last_refresh = time.time()
        if not self.load_from_env():
            self.load_from_file()

    @property
    def available(self) -> int:
        return len(self._proxies) - len(self._bad)

    @property
    def total(self) -> int:
        return len(self._proxies)

    @property
    def enabled(self) -> bool:
        return bool(self._proxies)


proxy_manager = ProxyManager()


def setup_proxies() -> None:
    loaded = proxy_manager.load_from_env()
    if not loaded:
        loaded = proxy_manager.load_from_file()
    if loaded:
        print(f"[proxy] {proxy_manager.total} proxies loaded, {proxy_manager.available} available", flush=True)
    else:
        print("[proxy] no proxies configured", flush=True)
