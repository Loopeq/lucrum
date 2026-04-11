from __future__ import annotations

from typing import Any

import requests

from app.core.config import settings


class SteamApisError(RuntimeError):
    pass


class SteamApisClient:
    base_url = "https://api.steamapis.com"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or settings.steam_api_key

    def fetch_inventory(
        self,
        steam_id: str,
        *,
        app_id: int = 730,
        context_id: int = 2,
    ) -> dict[str, Any]:
        self._require_api_key()

        data, status_code = self._get_json(
            f"{self.base_url}/steam/inventory/{steam_id}/{app_id}/{context_id}",
            timeout=45,
        )
        if not isinstance(data, dict):
            raise SteamApisError("SteamApis inventory response has invalid format")

        if status_code >= 400:
            raise SteamApisError(self._format_api_error(data, status_code, resource="inventory"))

        success = data.get("success")
        if success not in (1, True, "1"):
            raise SteamApisError("SteamApis inventory request was not successful")

        return data

    def fetch_profile(self, steam_id: str) -> dict[str, Any]:
        self._require_api_key()

        data, status_code = self._get_json(
            f"{self.base_url}/steam/profile/{steam_id}",
            timeout=30,
        )
        if not isinstance(data, dict):
            raise SteamApisError("SteamApis profile response has invalid format")
        if status_code >= 400:
            raise SteamApisError(self._format_api_error(data, status_code, resource="profile"))

        return data

    @staticmethod
    def build_avatar_url(avatar_hash: str | None, size: str = "full") -> str | None:
        hash_value = str(avatar_hash or "").strip()
        if not hash_value:
            return None

        suffix_map = {
            "icon": "",
            "medium": "_medium",
            "full": "_full",
        }
        suffix = suffix_map.get(size, "_full")
        return f"https://avatars.fastly.steamstatic.com/{hash_value}{suffix}.jpg"

    def _require_api_key(self) -> None:
        if not self.api_key:
            raise SteamApisError("SteamApis API key is not configured")

    def _get_json(self, url: str, *, timeout: int) -> tuple[Any, int]:
        try:
            response = requests.get(
                url,
                params={"api_key": self.api_key},
                headers={"Accept": "application/json", "User-Agent": "Lucrum/1.0"},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise SteamApisError("SteamApis request failed") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise SteamApisError("SteamApis returned invalid JSON") from exc

        return data, response.status_code

    @staticmethod
    def _format_api_error(data: dict[str, Any], status_code: int, *, resource: str) -> str:
        error_message = str(data.get("error") or "").strip()
        if error_message:
            return error_message

        if status_code == 401:
            return "SteamApis API key is invalid or unauthorized"
        if status_code == 403:
            return "SteamApis access is forbidden for this request"
        if status_code == 404:
            return f"SteamApis could not retrieve the requested Steam {resource}"
        if status_code == 429:
            return "SteamApis is rate limiting the current backend IP"
        return "SteamApis request failed"
