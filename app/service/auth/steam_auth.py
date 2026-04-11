from __future__ import annotations

import re
from dataclasses import asdict
from typing import Mapping
from urllib.parse import urlencode

import requests
from fastapi import Request, Response

from app.core.config import settings
from app.core.security import dumps_signed_payload, loads_signed_payload
from app.domain.models import SteamProfile
from app.infrastructure.clients.steam import SteamApisClient, SteamApisError, SteamCommunityClient

STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"
STEAM_ID_RE = re.compile(r"/id/(\d+)$")


class SteamAuthService:
    session_ttl_sec = 60 * 60 * 24 * 7

    def __init__(self) -> None:
        self.steamapis_client = SteamApisClient()
        self.steam_client = SteamCommunityClient()

    def build_login_url(self, request: Request) -> str:
        realm = self._realm(request)
        return_to = self._return_url(request)
        params = {
            "openid.ns": "http://specs.openid.net/auth/2.0",
            "openid.mode": "checkid_setup",
            "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
            "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
            "openid.realm": realm,
            "openid.return_to": return_to,
        }
        return f"{STEAM_OPENID_URL}?{urlencode(params)}"

    def complete_sign_in(self, query_params: Mapping[str, str]) -> SteamProfile:
        claimed_id = query_params.get("openid.claimed_id", "")
        steam_id = self._extract_steam_id(claimed_id)
        if not steam_id:
            raise ValueError("Steam claimed_id is missing or invalid")

        self._validate_openid_response(query_params)
        return self.fetch_profile(steam_id)

    def fetch_profile(self, steam_id: str) -> SteamProfile:
        profile_url = f"https://steamcommunity.com/profiles/{steam_id}"
        steamapis_player = {}
        fallback_player = {}

        if settings.steam_api_key:
            try:
                steamapis_player = self.steamapis_client.fetch_profile(steam_id)
            except SteamApisError:
                steamapis_player = {}

        try:
            fallback_player = self.steam_client.fetch_public_profile(steam_id)
        except Exception:
            fallback_player = {}

        return SteamProfile(
            steam_id=steam_id,
            persona_name=(
                steamapis_player.get("name")
                or fallback_player.get("personaname")
                or f"Steam User {steam_id[-4:]}"
            ),
            avatar_url=(
                self.steamapis_client.build_avatar_url(steamapis_player.get("avatarHash"), size="full")
                or fallback_player.get("avatarfull")
                or fallback_player.get("avatarmedium")
                or fallback_player.get("avatar")
            ),
            profile_url=(
                self._steamapis_profile_url(steam_id, steamapis_player)
                or fallback_player.get("profileurl")
                or profile_url
            ),
        )

    @staticmethod
    def _steamapis_profile_url(steam_id: str, player: dict) -> str | None:
        custom_url = str(player.get("customURL") or "").strip()
        if custom_url:
            return f"https://steamcommunity.com/id/{custom_url}"
        if player:
            return f"https://steamcommunity.com/profiles/{steam_id}"
        return None

    def get_session(self, request: Request, *, refresh_profile: bool = True) -> SteamProfile | None:
        token = request.cookies.get(settings.api_session_cookie_name)
        if not token:
            return None

        payload = loads_signed_payload(token)
        if not payload:
            return None

        steam_id = str(payload.get("steam_id") or "").strip()
        persona_name = str(payload.get("persona_name") or "").strip()
        if not steam_id or not persona_name:
            return None

        avatar_url = str(payload.get("avatar_url") or "").strip() or None
        profile_url = str(payload.get("profile_url") or "").strip() or None
        profile = SteamProfile(
            steam_id=steam_id,
            persona_name=persona_name,
            avatar_url=avatar_url,
            profile_url=profile_url,
        )
        return self._refresh_stale_profile(profile) if refresh_profile else profile

    def profile_needs_refresh(self, profile: SteamProfile) -> bool:
        return (
            not profile.avatar_url
            or not profile.profile_url
            or profile.persona_name.startswith("Steam User ")
        )

    def profiles_differ(self, left: SteamProfile, right: SteamProfile) -> bool:
        return (
            left.persona_name != right.persona_name
            or left.avatar_url != right.avatar_url
            or left.profile_url != right.profile_url
        )

    def _refresh_stale_profile(self, profile: SteamProfile) -> SteamProfile:
        if not self.profile_needs_refresh(profile):
            return profile

        try:
            fresh_profile = self.fetch_profile(profile.steam_id)
        except Exception:
            return profile

        return SteamProfile(
            steam_id=profile.steam_id,
            persona_name=fresh_profile.persona_name or profile.persona_name,
            avatar_url=fresh_profile.avatar_url or profile.avatar_url,
            profile_url=fresh_profile.profile_url or profile.profile_url,
        )

    def attach_session(self, response: Response, profile: SteamProfile) -> None:
        token = dumps_signed_payload(asdict(profile))
        response.set_cookie(
            key=settings.api_session_cookie_name,
            value=token,
            max_age=self.session_ttl_sec,
            httponly=True,
            samesite="lax",
            secure=settings.api_secure_cookies,
            path="/",
        )

    def clear_session(self, response: Response) -> None:
        response.delete_cookie(
            key=settings.api_session_cookie_name,
            httponly=True,
            samesite="lax",
            secure=settings.api_secure_cookies,
            path="/",
        )

    def success_redirect_url(self) -> str:
        return settings.frontend_url

    def failure_redirect_url(self) -> str:
        separator = "&" if "?" in settings.frontend_url else "?"
        return f"{settings.frontend_url}{separator}auth=failed"

    def _realm(self, request: Request) -> str:
        configured = settings.steam_openid_realm.strip()
        return configured or str(request.base_url).rstrip("/")

    def _return_url(self, request: Request) -> str:
        configured = settings.steam_openid_return_url.strip()
        if configured:
            return configured
        return f"{self._realm(request)}/api/v1/auth/steam/callback"

    def _validate_openid_response(self, query_params: Mapping[str, str]) -> None:
        payload = {key: value for key, value in query_params.items() if key.startswith("openid.")}
        payload["openid.mode"] = "check_authentication"

        response = requests.post(STEAM_OPENID_URL, data=payload, timeout=15)
        response.raise_for_status()

        if "is_valid:true" not in response.text:
            raise ValueError("Steam OpenID validation failed")

    @staticmethod
    def _extract_steam_id(claimed_id: str) -> str | None:
        match = STEAM_ID_RE.search(claimed_id or "")
        return match.group(1) if match else None


steam_auth_service = SteamAuthService()
