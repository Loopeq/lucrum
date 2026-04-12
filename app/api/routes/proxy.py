from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.engine import get_session
from app.infrastructure.database.proxy import Proxy

router = APIRouter(prefix="/api/v1/proxies", tags=["proxies"])


class ProxyCreate(BaseModel):
    url: str
    source: str = "manual"
    note: str | None = None


class ProxyResponse(BaseModel):
    id: int
    url: str
    protocol: str
    host: str
    port: int
    username: str | None
    password: str | None
    source: str
    is_active: bool
    fail_count: int
    success_count: int
    last_check_at: datetime | None
    last_fail_at: datetime | None
    note: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProxyBulkCreate(BaseModel):
    urls: list[str]
    source: str = "manual"


class ProxyMarkRequest(BaseModel):
    url: str


@router.get("", response_model=list[ProxyResponse])
async def list_proxies(
    active_only: bool = False,
    session: AsyncSession = Depends(get_session),
) -> list[Proxy]:
    stmt = select(Proxy).order_by(Proxy.id)
    if active_only:
        stmt = stmt.where(Proxy.is_active.is_(True)).where(Proxy.fail_count < 5)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.post("", response_model=ProxyResponse, status_code=201)
async def add_proxy(
    body: ProxyCreate,
    session: AsyncSession = Depends(get_session),
) -> Proxy:
    from urllib.parse import urlparse

    result = await session.execute(select(Proxy).where(Proxy.url == body.url))
    existing = result.scalar_one_or_none()
    if existing:
        existing.is_active = True
        existing.fail_count = 0
        existing.source = body.source
        if body.note is not None:
            existing.note = body.note
        existing.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(existing)
        return existing

    parsed = urlparse(body.url)
    proxy = Proxy(
        url=body.url,
        protocol=parsed.scheme or "http",
        host=parsed.hostname or "",
        port=parsed.port or (443 if parsed.scheme == "https" else 80),
        username=parsed.username,
        password=parsed.password,
        source=body.source,
        note=body.note,
    )
    session.add(proxy)
    await session.commit()
    await session.refresh(proxy)
    return proxy


@router.post("/bulk", response_model=list[ProxyResponse], status_code=201)
async def add_proxies_bulk(
    body: ProxyBulkCreate,
    session: AsyncSession = Depends(get_session),
) -> list[Proxy]:
    from urllib.parse import urlparse

    created = []
    for url in body.urls:
        result = await session.execute(select(Proxy).where(Proxy.url == url))
        existing = result.scalar_one_or_none()
        if existing:
            existing.is_active = True
            existing.fail_count = 0
            existing.source = body.source
            existing.updated_at = datetime.now(timezone.utc)
            created.append(existing)
            continue

        parsed = urlparse(url)
        proxy = Proxy(
            url=url,
            protocol=parsed.scheme or "http",
            host=parsed.hostname or "",
            port=parsed.port or (443 if parsed.scheme == "https" else 80),
            username=parsed.username,
            password=parsed.password,
            source=body.source,
        )
        session.add(proxy)
        created.append(proxy)

    await session.commit()
    for proxy in created:
        await session.refresh(proxy)
    return created


@router.delete("/{proxy_id}", status_code=204)
async def delete_proxy(
    proxy_id: int,
    session: AsyncSession = Depends(get_session),
) -> None:
    result = await session.execute(select(Proxy).where(Proxy.id == proxy_id))
    proxy = result.scalar_one_or_none()
    if not proxy:
        raise HTTPException(status_code=404, detail="Proxy not found")
    await session.delete(proxy)
    await session.commit()


@router.post("/mark-good", response_model=ProxyResponse)
async def mark_good(
    body: ProxyMarkRequest,
    session: AsyncSession = Depends(get_session),
) -> Proxy:
    result = await session.execute(select(Proxy).where(Proxy.url == body.url))
    proxy = result.scalar_one_or_none()
    if not proxy:
        raise HTTPException(status_code=404, detail="Proxy not found")
    proxy.success_count += 1
    proxy.fail_count = 0
    proxy.is_active = True
    proxy.last_check_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(proxy)
    return proxy


@router.post("/mark-bad", response_model=ProxyResponse)
async def mark_bad(
    body: ProxyMarkRequest,
    session: AsyncSession = Depends(get_session),
) -> Proxy:
    result = await session.execute(select(Proxy).where(Proxy.url == body.url))
    proxy = result.scalar_one_or_none()
    if not proxy:
        raise HTTPException(status_code=404, detail="Proxy not found")
    proxy.fail_count += 1
    proxy.last_fail_at = datetime.now(timezone.utc)
    if proxy.fail_count >= 5:
        proxy.is_active = False
    await session.commit()
    await session.refresh(proxy)
    return proxy