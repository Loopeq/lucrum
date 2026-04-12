from __future__ import annotations

import os
from typing import List


def load_proxies_from_env_sync() -> List[str]:
    proxy_list = os.getenv("LUCRUM_PROXY_LIST", os.getenv("PROXY_LIST", "")).strip()
    if proxy_list:
        return [p.strip() for p in proxy_list.split(",") if p.strip()]

    user = os.getenv("LUCRUM_WEBSHARE_PROXY_USER", os.getenv("WEBSHARE_PROXY_USER", "")).strip()
    password = os.getenv("LUCRUM_WEBSHARE_PROXY_PASS", os.getenv("WEBSHARE_PROXY_PASS", "")).strip()
    if user and password:
        return [f"http://{user}:{password}@proxy.webshare.io:80"]

    return []


def load_proxies_from_file_sync(path: str = "proxies.txt") -> List[str]:
    if not os.path.exists(path):
        return []
    with open(path) as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return lines