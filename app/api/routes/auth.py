from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from app.service.auth import steam_auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/steam/login")
async def steam_login(request: Request) -> RedirectResponse:
    return RedirectResponse(steam_auth_service.build_login_url(request), status_code=307)


@router.get("/steam/callback")
async def steam_callback(request: Request) -> RedirectResponse:
    try:
        profile = steam_auth_service.complete_sign_in(request.query_params)
    except Exception:
        return RedirectResponse(steam_auth_service.failure_redirect_url(), status_code=307)

    response = RedirectResponse(steam_auth_service.success_redirect_url(), status_code=307)
    steam_auth_service.attach_session(response, profile)
    return response


@router.get("/session")
async def auth_session(request: Request, response: Response) -> dict:
    raw_profile = steam_auth_service.get_session(request, refresh_profile=False)
    profile = raw_profile
    if raw_profile and steam_auth_service.profile_needs_refresh(raw_profile):
        try:
            refreshed_profile = steam_auth_service.fetch_profile(raw_profile.steam_id)
        except Exception:
            refreshed_profile = raw_profile

        if steam_auth_service.profiles_differ(raw_profile, refreshed_profile):
            steam_auth_service.attach_session(response, refreshed_profile)
        profile = refreshed_profile

    return {
        "authenticated": profile is not None,
        "user": asdict(profile) if profile else None,
    }


@router.post("/logout")
async def logout() -> Response:
    response = Response(status_code=204)
    steam_auth_service.clear_session(response)
    return response
