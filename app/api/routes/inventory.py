from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Request

from app.service.auth import steam_auth_service
from app.service.inventory import inventory_sell_route_service, steam_inventory_service

router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])


@router.get("")
async def get_inventory(request: Request) -> dict:
    profile = steam_auth_service.get_session(request)
    if profile is None:
        raise HTTPException(status_code=401, detail="Steam authentication required")

    inventory = steam_inventory_service.fetch_inventory(profile)
    return asdict(inventory)


@router.get("/routes")
async def get_inventory_routes(request: Request) -> dict:
    profile = steam_auth_service.get_session(request)
    if profile is None:
        raise HTTPException(status_code=401, detail="Steam authentication required")

    inventory = steam_inventory_service.fetch_inventory(profile)
    routes = inventory_sell_route_service.build_routes(inventory)
    return asdict(routes)
