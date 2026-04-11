from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.domain.models import (
    SteamInventoryItem,
    SteamInventoryResult,
    SteamInventorySummary,
    SteamProfile,
)
from app.infrastructure.clients.steam import SteamApisClient, SteamApisError


class SteamInventoryService:
    def __init__(self) -> None:
        self.client = SteamApisClient()

    def fetch_inventory(self, profile: SteamProfile) -> SteamInventoryResult:
        cached_result = self._read_cache(profile.steam_id)
        if cached_result and self._is_cache_fresh(cached_result):
            cached_result.source = "cache"
            cached_result.notice = None
            return cached_result

        try:
            payload = self.client.fetch_inventory(profile.steam_id)
        except SteamApisError as exc:
            if cached_result is not None:
                cached_result.source = "cache"
                cached_result.notice = f"Steam inventory sync delayed. Showing cached data. Reason: {exc}"
                return cached_result
            return self._empty_result(profile, str(exc))

        assets = payload.get("assets", [])
        descriptions = payload.get("descriptions", [])

        description_map = {
            self._description_key(description): description
            for description in descriptions
            if self._description_key(description)
        }

        aggregated: dict[str, SteamInventoryItem] = {}

        for asset in assets:
            description = description_map.get(self._asset_key(asset))
            if not description:
                continue

            market_hash_name = str(description.get("market_hash_name") or description.get("name") or "").strip()
            if not market_hash_name:
                continue

            quantity = self._asset_amount(asset)
            tradable = bool(description.get("tradable"))
            marketable = bool(description.get("marketable"))

            if market_hash_name not in aggregated:
                tags = self._extract_tags(description)
                aggregated[market_hash_name] = SteamInventoryItem(
                    key=market_hash_name,
                    name=str(description.get("name") or market_hash_name),
                    market_hash_name=market_hash_name,
                    quantity=0,
                    tradable=tradable,
                    marketable=marketable,
                    icon_url=self._build_item_icon_url(description),
                    name_color=self._normalize_name_color(description.get("name_color")),
                    item_type=tags.get("type"),
                    weapon=tags.get("weapon"),
                    exterior=tags.get("exterior"),
                    rarity=tags.get("rarity"),
                    collection=tags.get("collection"),
                )

            item = aggregated[market_hash_name]
            item.quantity += quantity
            item.tradable = item.tradable or tradable
            item.marketable = item.marketable or marketable

        items = sorted(
            aggregated.values(),
            key=lambda item: (
                not item.marketable,
                not item.tradable,
                item.name.lower(),
            ),
        )

        summary = SteamInventorySummary(
            steam_id=profile.steam_id,
            persona_name=profile.persona_name,
            total_assets=sum(item.quantity for item in items),
            unique_items=len(items),
            tradable_assets=sum(item.quantity for item in items if item.tradable),
            marketable_assets=sum(item.quantity for item in items if item.marketable),
        )

        result = SteamInventoryResult(
            summary=summary,
            items=items,
            source="live",
            last_synced_at=datetime.now(timezone.utc).isoformat(),
        )
        self._write_cache(profile.steam_id, result)
        return result

    def _cache_root(self) -> Path:
        cache_dir = Path(settings.inventory_cache_dir)
        if not cache_dir.is_absolute():
            cache_dir = Path(__file__).resolve().parents[3] / cache_dir
        return cache_dir

    def _cache_path(self, steam_id: str) -> Path:
        return self._cache_root() / f"{steam_id}.json"

    def _write_cache(self, steam_id: str, result: SteamInventoryResult) -> None:
        path = self._cache_path(steam_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(result), ensure_ascii=False), encoding="utf-8")
        except (OSError, TypeError, ValueError):
            return

    def _read_cache(self, steam_id: str) -> SteamInventoryResult | None:
        path = self._cache_path(steam_id)
        if not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

        if not isinstance(payload, dict):
            return None

        summary_payload = payload.get("summary")
        items_payload = payload.get("items")
        if not isinstance(summary_payload, dict) or not isinstance(items_payload, list):
            return None

        try:
            summary = SteamInventorySummary(**summary_payload)
            items = [SteamInventoryItem(**item) for item in items_payload if isinstance(item, dict)]
        except TypeError:
            return None

        return SteamInventoryResult(
            summary=summary,
            items=items,
            source=str(payload.get("source") or "cache"),
            notice=payload.get("notice") if isinstance(payload.get("notice"), str) else None,
            last_synced_at=payload.get("last_synced_at") if isinstance(payload.get("last_synced_at"), str) else None,
        )

    def _is_cache_fresh(self, result: SteamInventoryResult) -> bool:
        if not result.last_synced_at:
            return False

        try:
            synced_at = datetime.fromisoformat(result.last_synced_at)
        except ValueError:
            return False

        return (datetime.now(timezone.utc) - synced_at).total_seconds() <= settings.inventory_cache_ttl_sec

    @staticmethod
    def _empty_result(profile: SteamProfile, notice: str) -> SteamInventoryResult:
        return SteamInventoryResult(
            summary=SteamInventorySummary(
                steam_id=profile.steam_id,
                persona_name=profile.persona_name,
                total_assets=0,
                unique_items=0,
                tradable_assets=0,
                marketable_assets=0,
            ),
            items=[],
            source="unavailable",
            notice=notice,
        )

    @staticmethod
    def _build_item_icon_url(description: dict) -> str | None:
        icon_path = str(description.get("icon_url_large") or description.get("icon_url") or "").strip()
        if not icon_path:
            return None
        return f"https://community.cloudflare.steamstatic.com/economy/image/{icon_path}/96fx96f"

    @staticmethod
    def _description_key(description: dict) -> str:
        class_id = str(description.get("classid") or "").strip()
        instance_id = str(description.get("instanceid") or "0").strip()
        return f"{class_id}_{instance_id}" if class_id else ""

    @staticmethod
    def _asset_key(asset: dict) -> str:
        class_id = str(asset.get("classid") or "").strip()
        instance_id = str(asset.get("instanceid") or "0").strip()
        return f"{class_id}_{instance_id}" if class_id else ""

    @staticmethod
    def _asset_amount(asset: dict) -> int:
        amount = asset.get("amount") or 1
        try:
            return max(1, int(amount))
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def _normalize_name_color(value: object) -> str | None:
        color = str(value or "").strip()
        if not color:
            return None
        return color if color.startswith("#") else f"#{color}"

    @staticmethod
    def _extract_tags(description: dict) -> dict[str, str | None]:
        result = {
            "type": None,
            "weapon": None,
            "exterior": None,
            "rarity": None,
            "collection": None,
        }
        for tag in description.get("tags") or []:
            if not isinstance(tag, dict):
                continue

            category = str(tag.get("category") or "").lower()
            localized = str(tag.get("localized_tag_name") or tag.get("name") or "").strip()
            if not localized:
                continue

            if category in {"type", "item_class"} and result["type"] is None:
                result["type"] = localized
            elif category in {"weapon"} and result["weapon"] is None:
                result["weapon"] = localized
            elif category in {"exterior"} and result["exterior"] is None:
                result["exterior"] = localized
            elif category in {"rarity"} and result["rarity"] is None:
                result["rarity"] = localized
            elif category in {"collection"} and result["collection"] is None:
                result["collection"] = localized
        return result


steam_inventory_service = SteamInventoryService()
