from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, update

from app.infrastructure.database.engine import async_session
from app.infrastructure.database.proxy import Proxy

logger = logging.getLogger(__name__)

_MAX_FAILS = 5


class ProxyManager:
    """Round-robin async proxy rotation with DB-backed failure tracking."""

    def __init__(self) -> None:
        self._index = 0
        self._cache: list[str] = []
        self._cache_ts: float = 0.0
        self._CACHE_TTL = 60.0

    async def _refresh_cache(self) -> None:
        now = time.time()
        if self._cache and now - self._cache_ts < self._CACHE_TTL:
            return
        proxies = await self.list_active()
        self._cache = [p.url for p in proxies]
        self._cache_ts = now

    async def add(
        self,
        url: str,
        *,
        source: str = "manual",
        note: str | None = None,
    ) -> Proxy:
        from urllib.parse import urlparse

        parsed = urlparse(url)
        scheme = parsed.scheme or "http"
        host = parsed.hostname or ""
        port = parsed.port or (443 if scheme == "https" else 80)
        username = parsed.username
        password = parsed.password

        async with async_session() as session:
            result = await session.execute(select(Proxy).where(Proxy.url == url))
            existing = result.scalar_one_or_none()
            if existing:
                existing.is_active = True
                existing.fail_count = 0
                existing.source = source
                if note is not None:
                    existing.note = note
                existing.updated_at = datetime.now(timezone.utc)
                await session.commit()
                await session.refresh(existing)
                return existing

            proxy = Proxy(
                url=url,
                protocol=scheme,
                host=host,
                port=port,
                username=username,
                password=password,
                source=source,
                note=note,
            )
            session.add(proxy)
            await session.commit()
            await session.refresh(proxy)
            return proxy

    async def add_many(self, urls: List[str], *, source: str = "manual") -> List[Proxy]:
        proxies = []
        for url in urls:
            proxy = await self.add(url, source=source)
            proxies.append(proxy)
        return proxies

    async def remove(self, url: str) -> bool:
        async with async_session() as session:
            result = await session.execute(select(Proxy).where(Proxy.url == url))
            proxy = result.scalar_one_or_none()
            if not proxy:
                return False
            await session.delete(proxy)
            await session.commit()
            return True

    async def get(self) -> Optional[str]:
        await self._refresh_cache()
        if not self._cache:
            return None
        idx = self._index % len(self._cache)
        self._index += 1
        return self._cache[idx]

    def get_sync(self) -> Optional[str]:
        if not self._cache:
            return None
        idx = self._index % len(self._cache)
        self._index += 1
        return self._cache[idx]

    def mark_bad_sync(self, url: str) -> None:
        if url in self._cache:
            self._cache.remove(url)
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.mark_bad(url))
        except RuntimeError:
            try:
                asyncio.run(self.mark_bad(url))
            except Exception:
                pass

    async def mark_bad(self, url: str) -> None:
        async with async_session() as session:
            await session.execute(
                update(Proxy)
                .where(Proxy.url == url)
                .values(
                    fail_count=Proxy.fail_count + 1,
                    last_fail_at=datetime.now(timezone.utc),
                )
            )
            await session.execute(
                update(Proxy)
                .where(Proxy.url == url)
                .where(Proxy.fail_count >= _MAX_FAILS)
                .values(is_active=False)
            )
            await session.commit()
            self._cache_ts = 0.0

    async def mark_good(self, url: str) -> None:
        async with async_session() as session:
            await session.execute(
                update(Proxy)
                .where(Proxy.url == url)
                .values(
                    success_count=Proxy.success_count + 1,
                    fail_count=0,
                    is_active=True,
                    last_check_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()
            self._cache_ts = 0.0

    async def list_all(self) -> List[Proxy]:
        async with async_session() as session:
            result = await session.execute(
                select(Proxy).order_by(Proxy.id)
            )
            return list(result.scalars().all())

    async def list_active(self) -> List[Proxy]:
        async with async_session() as session:
            result = await session.execute(
                select(Proxy)
                .where(Proxy.is_active.is_(True))
                .where(Proxy.fail_count < _MAX_FAILS)
                .order_by(Proxy.id)
            )
            return list(result.scalars().all())

    @property
    def available_sync(self) -> int:
        return 0

    @property
    def total_sync(self) -> int:
        return 0


proxy_manager = ProxyManager()


async def setup_proxies() -> None:
    from app.core.config import settings

    proxy_list = settings.proxy_list.strip()
    if proxy_list:
        urls = [u.strip() for u in proxy_list.split(",") if u.strip()]
        await proxy_manager.add_many(urls, source="env")

    from app.infrastructure.network.proxy_legacy import load_proxies_from_env_sync, load_proxies_from_file_sync

    loaded_urls = load_proxies_from_env_sync()
    if not loaded_urls:
        loaded_urls = load_proxies_from_file_sync()

    if loaded_urls:
        await proxy_manager.add_many(loaded_urls, source="startup")

    proxies = await proxy_manager.list_active()
    total = len(proxies)
    print(f"[proxy] {total} proxies available", flush=True)