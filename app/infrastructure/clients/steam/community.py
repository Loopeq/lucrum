from __future__ import annotations

from typing import Any
from xml.etree import ElementTree

import requests

from app.infrastructure.network.http import HTTPError, request

STEAM_IMAGE_BASE_URL = "https://community.cloudflare.steamstatic.com/economy/image"


class SteamCommunityError(RuntimeError):
    pass


class SteamCommunityClient:
    def fetch_inventory(
        self,
        steam_id: str,
        *,
        app_id: int = 730,
        context_id: int = 2,
        language: str = "english",
        count: int = 2000,
        max_pages: int = 10,
    ) -> dict[str, Any]:
        assets: list[dict[str, Any]] = []
        descriptions: list[dict[str, Any]] = []
        last_assetid: str | None = None

        for _ in range(max_pages):
            params: dict[str, Any] = {
                "l": language,
                "count": count,
            }
            if last_assetid:
                params["start_assetid"] = last_assetid

            try:
                data = request(
                    "GET",
                    f"https://steamcommunity.com/inventory/{steam_id}/{app_id}/{context_id}",
                    params=params,
                    timeout=45,
                    retries=1,
                )
            except HTTPError as exc:
                message = str(exc)
                if "HTTP 403" in message:
                    raise SteamCommunityError("Steam inventory is private or temporarily unavailable") from exc
                if "HTTP 429" in message:
                    raise SteamCommunityError("Steam is rate limiting inventory requests for the current backend IP") from exc
                raise SteamCommunityError("Steam inventory is temporarily unavailable") from exc

            if not isinstance(data, dict):
                raise SteamCommunityError("Steam inventory response has invalid format")

            if not data.get("success"):
                raise SteamCommunityError(data.get("Error") or data.get("error") or "Steam inventory is unavailable")

            chunk_assets = data.get("assets") or []
            chunk_descriptions = data.get("descriptions") or []
            if isinstance(chunk_assets, list):
                assets.extend(asset for asset in chunk_assets if isinstance(asset, dict))
            if isinstance(chunk_descriptions, list):
                descriptions.extend(description for description in chunk_descriptions if isinstance(description, dict))

            if not data.get("more_items"):
                break

            next_assetid = data.get("last_assetid")
            if not next_assetid or next_assetid == last_assetid:
                break
            last_assetid = str(next_assetid)

        return {
            "assets": assets,
            "descriptions": descriptions,
        }

    def fetch_player_summary(self, steam_id: str, api_key: str) -> dict[str, Any]:
        data = request(
            "GET",
            "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v0002/",
            params={"key": api_key, "steamids": steam_id},
        )
        if not isinstance(data, dict):
            raise SteamCommunityError("Steam player summary response has invalid format")
        players = data.get("response", {}).get("players", [])
        return players[0] if players else {}

    def fetch_public_profile(self, steam_id: str) -> dict[str, Any]:
        profile_url = f"https://steamcommunity.com/profiles/{steam_id}"
        try:
            response = requests.get(
                f"{profile_url}/?xml=1",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=20,
            )
            response.raise_for_status()
            root = ElementTree.fromstring(response.text)
        except (requests.RequestException, ElementTree.ParseError) as exc:
            raise SteamCommunityError("Steam profile is unavailable") from exc

        return {
            "personaname": root.findtext("steamID") or None,
            "avatar": root.findtext("avatarIcon") or None,
            "avatarmedium": root.findtext("avatarMedium") or None,
            "avatarfull": root.findtext("avatarFull") or None,
            "profileurl": profile_url,
        }

    @staticmethod
    def build_icon_url(icon_path: str | None, size: str = "96fx96f") -> str | None:
        if not icon_path:
            return None
        return f"{STEAM_IMAGE_BASE_URL}/{icon_path}/{size}"
