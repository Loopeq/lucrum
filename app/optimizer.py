from __future__ import annotations

import argparse
import json
import sys
import threading
import time

from typing import Any, Dict, List, Optional, Tuple

from app.schemas import MarketItem, Opportunity, PortfolioLine, PortfolioResult
from app.metrics import summarize_market_counts, build_overlap_stats

from app.client import (
    SkinportAdapter,
    MarketCSGOAdapter,
    WaxpeerAdapter,
    SteamReferenceAdapter,
    CSFloatAdapter,
    DMarketAdapter,
)
from app.client.base import (

    safe_float,
    combined_liquidity_score,
    conservative_liquidity_cap,
    is_clean_skin_name,
    listing_has_customizations,
    percentile_price,
    median_price,
    filter_outliers_iqr,
)

def consensus_anchor_for_group(group: List[MarketItem]) -> Optional[float]:
    prices: List[float] = []
    for item in group:
        if item.buy_price and item.buy_price > 0:
            prices.append(float(item.buy_price))
        validated_sell = bool(
            (item.historical_points and item.historical_points > 0)
            or (item.weekly_sales_estimate and item.weekly_sales_estimate > 0)
            or item.extra.get("skinport_live_recent_sales_ref")
        )
        if validated_sell and item.sell_reference_price and item.sell_reference_price > 0:
            prices.append(float(item.sell_reference_price))
    if len(prices) < 2:
        return median_price(prices)
    filtered, _ = filter_outliers_iqr(prices)
    p35 = percentile_price(filtered, 0.35)
    med = median_price(filtered)
    candidates = [p for p in (p35, med) if p and p > 0]
    return min(candidates) if candidates else median_price(filtered)


def market_buy_anchor_for_name(
    items: List[MarketItem],
    name: str,
    *,
    exclude_market: Optional[str] = None,
) -> Optional[float]:
    preferred = [
        float(item.buy_price)
        for item in items
        if item.name == name and item.buy_price and item.buy_price > 0 and item.market != exclude_market
    ]
    prices = preferred or [
        float(item.buy_price)
        for item in items
        if item.name == name and item.buy_price and item.buy_price > 0
    ]
    if not prices:
        return None
    if len(prices) < 2:
        return median_price(prices)
    filtered, _ = filter_outliers_iqr(prices)
    p35 = percentile_price(filtered, 0.35)
    med = median_price(filtered)
    candidates = [p for p in (p35, med) if p and p > 0]
    return min(candidates) if candidates else median_price(filtered)


def is_clean_market_item(item: MarketItem) -> bool:
    if not is_clean_skin_name(item.name):
        return False
    if listing_has_customizations(item.extra):
        return False
    return True


class ROIOptimizer:
    def __init__(
        self,
        budget: float,
        risk_aversion: float = 0.35,
        max_item_share: float = 0.30,
        min_roi_pct: float = 1.0,
        step: float = 1.0,
    ) -> None:
        self.budget = budget
        self.risk_aversion = risk_aversion
        self.max_item_share = max_item_share
        self.min_roi_pct = min_roi_pct
        self.step = step

    def build_opportunities(self, items: List[MarketItem]) -> List[Opportunity]:
        by_name: Dict[str, List[MarketItem]] = {}
        for item in items:
            if item.name:
                by_name.setdefault(item.name, []).append(item)

        consensus_anchor_by_name: Dict[str, Optional[float]] = {
            name: consensus_anchor_for_group(group) for name, group in by_name.items()
        }

        opportunities: List[Opportunity] = []
        for name, group in by_name.items():
            consensus_anchor = consensus_anchor_by_name.get(name)
            for buy_item in group:
                if not buy_item.allow_as_buy:
                    continue
                for sell_item in group:
                    if not sell_item.allow_as_sell:
                        continue
                    if buy_item.market == sell_item.market:
                        continue
                    if sell_item.market == "Skinport" and not sell_item.extra.get("skinport_live_recent_sales_ref"):
                        continue

                    if sell_item.market == "Market.CSGO":
                        current_buy_order = safe_float(sell_item.extra.get("buy_order"))
                        if not current_buy_order or current_buy_order <= 0:
                            continue
                        gross_exit = float(current_buy_order)
                        sell_validated = True
                    else:
                        if sell_item.sell_reference_price is None:
                            continue
                        gross_exit = float(sell_item.sell_reference_price)
                        sell_validated = bool(
                            (sell_item.historical_points and sell_item.historical_points > 0)
                            or (sell_item.weekly_sales_estimate and sell_item.weekly_sales_estimate > 0)
                            or sell_item.extra.get("skinport_live_recent_sales_ref")
                        )

                        if consensus_anchor and consensus_anchor > 0:
                            if not sell_validated:
                                hard_cap = consensus_anchor * 1.35
                                gross_exit = min(gross_exit, hard_cap)
                            elif gross_exit > consensus_anchor * 3.0:
                                soft_cap = consensus_anchor * 1.75
                                gross_exit = min(gross_exit, soft_cap)

                    net_exit = gross_exit * (1.0 - sell_item.sell_fee_pct - sell_item.withdraw_fee_pct)
                    unit_cost = buy_item.buy_price * (1.0 + buy_item.buy_fee_pct)
                    if unit_cost <= 0 or net_exit <= 0:
                        continue
                    profit = net_exit - unit_cost
                    roi_pct = (profit / unit_cost) * 100.0
                    liquidity = min(buy_item.liquidity_score, sell_item.liquidity_score)
                    vol = max(buy_item.volatility_score, sell_item.volatility_score)
                    hold_days = max(buy_item.hold_days, sell_item.hold_days)
                    fee_drag = buy_item.buy_fee_pct + sell_item.sell_fee_pct + sell_item.withdraw_fee_pct

                    min_weekly_sales = min(
                        [v for v in [buy_item.weekly_sales_estimate, sell_item.weekly_sales_estimate] if v and v > 0],
                        default=None,
                    )
                    weekly_liquidity_cap = conservative_liquidity_cap(
                        (buy_item.weekly_sales_estimate or 0) * 0.35 if buy_item.weekly_sales_estimate else None,
                        (sell_item.weekly_sales_estimate or 0) * 0.35 if sell_item.weekly_sales_estimate else None,
                    )
                    depth_liquidity_cap = conservative_liquidity_cap(
                        (buy_item.market_depth_estimate or buy_item.quantity or 0) * 0.80,
                        (sell_item.market_depth_estimate or sell_item.quantity or 0) * 0.80,
                    )

                    risk_penalty = (
                        self.risk_aversion * (vol * 12.0)
                        + max(0.0, 2.2 - liquidity) * 2.0
                        + hold_days * 0.4
                        + fee_drag * 100.0 * 0.15
                    )
                    if min_weekly_sales is not None:
                        risk_penalty += max(0.0, 8.0 - min_weekly_sales) * 0.9
                    else:
                        risk_penalty += 1.25

                    risk_adjusted = roi_pct - risk_penalty
                    qty_cap = max(1, min(buy_item.quantity, sell_item.quantity if sell_item.quantity > 0 else buy_item.quantity))
                    qty_budget_cap = max(1, int((self.budget * self.max_item_share) / max(unit_cost, 1e-9)))
                    qty_cap = max(1, min(qty_cap, qty_budget_cap))
                    if depth_liquidity_cap is not None:
                        qty_cap = max(1, min(qty_cap, depth_liquidity_cap))
                    if weekly_liquidity_cap is not None:
                        qty_cap = max(1, min(qty_cap, weekly_liquidity_cap))

                    if risk_adjusted < self.min_roi_pct:
                        continue
                    opportunities.append(
                        Opportunity(
                            item_name=name,
                            buy_market=buy_item.market,
                            sell_market=sell_item.market,
                            buy_link=buy_item.link,
                            sell_link=sell_item.link,
                            unit_cost=unit_cost,
                            unit_net_exit=net_exit,
                            unit_profit=profit,
                            roi_pct=roi_pct,
                            risk_penalty=risk_penalty,
                            risk_adjusted_roi_pct=risk_adjusted,
                            quantity_cap=qty_cap,
                            buy_fee_pct=buy_item.buy_fee_pct,
                            sell_fee_pct=sell_item.sell_fee_pct,
                            withdraw_fee_pct=sell_item.withdraw_fee_pct,
                            liquidity_score=liquidity,
                            volatility_score=vol,
                            hold_days=hold_days,
                            sell_reference_price_used=gross_exit,
                            weekly_sales_limit_used=weekly_liquidity_cap or 0,
                            historical_source=sell_item.historical_source or buy_item.historical_source,
                            historical_points=max(sell_item.historical_points, buy_item.historical_points),
                        )
                    )
        opportunities.sort(key=lambda x: (x.risk_adjusted_roi_pct, x.roi_pct, x.liquidity_score), reverse=True)
        return opportunities

    def optimize(self, opportunities: List[Opportunity]) -> PortfolioResult:
        units = int(self.budget / self.step)
        bundles: List[Tuple[Opportunity, int, int, float]] = []
        for opp in opportunities:
            remaining = max(1, opp.quantity_cap)
            chunk = 1
            while remaining > 0:
                take = min(chunk, remaining)
                cost_units = int(round((opp.unit_cost * take) / self.step))
                if cost_units <= 0:
                    cost_units = 1
                bundles.append((opp, take, cost_units, opp.unit_profit * take))
                remaining -= take
                chunk *= 2

        dp_profit = [-10**18] * (units + 1)
        dp_prev: List[Optional[Tuple[int, int]]] = [None] * (units + 1)
        dp_profit[0] = 0.0

        for bundle_idx, (_, _, cost_units, total_profit) in enumerate(bundles):
            for b in range(units, cost_units - 1, -1):
                prev = dp_profit[b - cost_units]
                if prev <= -10**17:
                    continue
                candidate = prev + total_profit
                if candidate > dp_profit[b]:
                    dp_profit[b] = candidate
                    dp_prev[b] = (bundle_idx, b - cost_units)

        best_budget = max(range(units + 1), key=lambda i: dp_profit[i])
        best_profit = dp_profit[best_budget]
        if best_profit <= 0:
            return PortfolioResult(
                budget=round(self.budget, 2),
                invested=0.0,
                expected_profit=0.0,
                expected_roi_pct=0.0,
                lines=[],
                evaluated_opportunities=len(opportunities),
                notes=[],
            )

        chosen_counts: Dict[Tuple[str, str, str, str, str], Tuple[Opportunity, int]] = {}
        cursor = best_budget
        while cursor > 0 and dp_prev[cursor] is not None:
            bundle_idx, prev_cursor = dp_prev[cursor]
            opp, qty, _, _ = bundles[bundle_idx]
            key = (opp.item_name, opp.buy_market, opp.sell_market, opp.buy_link, opp.sell_link)
            if key in chosen_counts:
                existing_opp, existing_qty = chosen_counts[key]
                chosen_counts[key] = (existing_opp, existing_qty + qty)
            else:
                chosen_counts[key] = (opp, qty)
            cursor = prev_cursor

        merged = list(chosen_counts.values())
        merged.sort(key=lambda pair: pair[0].risk_adjusted_roi_pct, reverse=True)

        lines: List[PortfolioLine] = []
        invested = 0.0
        total_profit = 0.0
        for opp, qty in merged:
            invested += opp.unit_cost * qty
            total_profit += opp.unit_profit * qty
            lines.append(
                PortfolioLine(
                    path=[opp.buy_link, opp.sell_link, opp.buy_market, opp.sell_market, qty],
                    buy_link=opp.buy_link,
                    sell_link=opp.sell_link,
                    unit_cost=round(opp.unit_cost, 2),
                    unit_net_exit=round(opp.unit_net_exit, 2),
                    unit_profit=round(opp.unit_profit, 2),
                    quantity=qty,
                    expected_roi_pct=round(opp.roi_pct, 2),
                    risk_adjusted_roi_pct=round(opp.risk_adjusted_roi_pct, 2),
                    buy_market=opp.buy_market,
                    sell_market=opp.sell_market,
                    item_name=opp.item_name,
                    sell_reference_price_used=round(opp.sell_reference_price_used, 2),
                    weekly_sales_limit_used=opp.weekly_sales_limit_used,
                    historical_source=opp.historical_source,
                    historical_points=opp.historical_points,
                )
            )
        portfolio_roi = (total_profit / invested * 100.0) if invested > 0 else 0.0
        return PortfolioResult(
            budget=round(self.budget, 2),
            invested=round(invested, 2),
            expected_profit=round(total_profit, 2),
            expected_roi_pct=round(portfolio_roi, 2),
            lines=lines,
            evaluated_opportunities=len(opportunities),
            notes=[],
        )


def top_unique_names(items: List[MarketItem], limit: int) -> List[str]:
    seen: set[str] = set()
    ordered = sorted(items, key=lambda i: (i.liquidity_score, -i.buy_price), reverse=True)
    names: List[str] = []
    for item in ordered:
        if item.name not in seen:
            seen.add(item.name)
            names.append(item.name)
        if len(names) >= limit:
            break
    return names


def select_skinport_live_targets(items: List[MarketItem], limit: int) -> List[str]:
    by_name: Dict[str, List[MarketItem]] = {}
    for item in items:
        if item.name:
            by_name.setdefault(item.name, []).append(item)

    ranked: List[Tuple[float, str]] = []
    for name, group in by_name.items():
        has_skinport = any(x.market == "Skinport" for x in group)
        has_alt_buy = any(x.market != "Skinport" and x.allow_as_buy for x in group)
        if not has_skinport or not has_alt_buy:
            continue
        score = max((x.liquidity_score for x in group), default=0.0) + (len({x.market for x in group}) * 0.5)
        ranked.append((score, name))
    ranked.sort(reverse=True)
    return [name for _, name in ranked[:limit]]


def apply_skinport_live_sales(
    items: List[MarketItem],
    *,
    seconds: int,
    currency: str,
    locale: str = "en",
    target_limit: int = 150,
    min_samples: int = 2,
) -> List[str]:
    from app.client.base import robust_recent_sales_reference

    notes: List[str] = []
    if seconds <= 0:
        notes.append(
            "Skinport sell-side remains disabled without live sold events: the public HTTP API exposes /v1/items and aggregated /v1/sales/history, "
            "but not a per-item feed of recent closed sales."
        )
        return notes

    target_names = select_skinport_live_targets(items, target_limit)
    if not target_names:
        notes.append("Skinport live sales skipped: no overlapping Skinport sell targets were found.")
        return notes

    try:
        from skinport import SaleFeed  # type: ignore
    except Exception:
        notes.append(
            "Skinport live sales skipped: install optional package 'skinport' (pip install skinport) to consume the live sold-event feed. "
            "Until then Skinport is treated as buy-side only."
        )
        return notes

    target_set = set(target_names)
    sales_by_name: Dict[str, List[float]] = {}
    sold_events = 0
    matched_sales = 0
    errors: List[str] = []
    connect_error: Optional[str] = None

    def normalize_sale_price(raw: Any) -> Optional[float]:
        if raw is None:
            return None
        if isinstance(raw, int):
            return raw / 100.0
        if isinstance(raw, str) and raw.strip().isdigit():
            return int(raw.strip()) / 100.0
        parsed = safe_float(raw)
        if parsed is None:
            return None
        if parsed > 10000:
            return parsed / 100.0
        return parsed

    feed = SaleFeed(app_id=730, currency=currency, locale=locale)

    @feed.on_event
    def _handle(data: Any) -> None:
        nonlocal sold_events, matched_sales
        try:
            if not isinstance(data, dict) or data.get("eventType") != "sold":
                return
            sold_events += 1
            for sale in data.get("sales") or []:
                if not isinstance(sale, dict):
                    continue
                name = sale.get("marketHashName") or sale.get("market_hash_name")
                if not name or name not in target_set:
                    continue
                price = normalize_sale_price(sale.get("salePrice") or sale.get("sale_price"))
                if price is None or price <= 0:
                    continue
                sales_by_name.setdefault(name, []).append(price)
                if len(sales_by_name[name]) > 40:
                    sales_by_name[name] = sales_by_name[name][-40:]
                matched_sales += 1
        except Exception as exc:
            errors.append(str(exc))

    def _connect_safe() -> None:
        nonlocal connect_error
        try:
            feed.connect()
        except Exception as exc:
            msg = str(exc).strip() or exc.__class__.__name__
            lowered = msg.lower()
            if "403" in msg or "forbidden" in lowered or "cloudflare" in lowered or "blocked" in lowered:
                connect_error = (
                    "Skinport live sales unavailable: websocket blocked by Cloudflare/403 from this IP; "
                    "Skinport sell-side stays disabled and the optimizer falls back to buy-side only."
                )
            else:
                connect_error = f"Skinport live sales unavailable: {msg}. Skinport sell-side stays disabled."

    thread = threading.Thread(target=_connect_safe, daemon=True)
    thread.start()
    time.sleep(seconds)

    disconnected = False
    for obj in (feed, getattr(feed, "socket", None), getattr(feed, "client", None)):
        if obj is None:
            continue
        for attr in ("disconnect", "close", "stop"):
            fn = getattr(obj, attr, None)
            if callable(fn):
                try:
                    fn()
                    disconnected = True
                    break
                except Exception:
                    pass
        if disconnected:
            break
    thread.join(timeout=2.0)

    if connect_error and matched_sales == 0:
        notes.append(connect_error)
        if errors:
            notes.append(f"Skinport live sales parser warnings: {errors[:3]}")
        return notes

    updated = 0
    suspicious = 0
    for item in items:
        if item.market != "Skinport":
            continue
        recent_prices = sales_by_name.get(item.name) or []
        if len(recent_prices) < min_samples:
            continue
        recent_ref, raw_points, removed = robust_recent_sales_reference(recent_prices)
        if recent_ref is None or recent_ref <= 0:
            continue

        valid_samples = max(0, raw_points - removed)
        market_anchor = market_buy_anchor_for_name(items, item.name, exclude_market="Skinport")
        if market_anchor and market_anchor > 0:
            if recent_ref > market_anchor * 1.50 and valid_samples < 5:
                suspicious += 1
                continue
            if recent_ref > market_anchor * 2.00:
                suspicious += 1
                recent_ref = market_anchor * 1.35

        item.sell_reference_price = recent_ref
        item.allow_as_sell = True
        item.historical_source = "skinport_live_sales"
        item.historical_points = max(item.historical_points, raw_points)
        item.extra["skinport_live_recent_sales_ref"] = recent_ref
        item.extra["skinport_live_recent_sales_samples"] = valid_samples
        item.extra["skinport_sell_validation"] = "recent_closed_sales"
        if market_anchor and market_anchor > 0:
            item.extra["skinport_market_anchor"] = market_anchor
        updated += 1

    if updated:
        notes.append(
            f"Skinport live sales applied to {updated} items from {matched_sales} matched sold events over ~{seconds}s. "
            f"Sell-side now uses recent closed sales only; suspicious spikes rejected/clamped for {suspicious} items."
        )
    else:
        if connect_error:
            notes.append(connect_error)
        else:
            notes.append(
                f"Skinport live sales observed {sold_events} sold events and {matched_sales} matched tracked names, "
                f"but no item produced enough non-spike samples to enable sell-side (min_samples={min_samples})."
            )
    if errors:
        notes.append(f"Skinport live sales parser warnings: {errors[:3]}")
    return notes


def collect_items(
    include_skinport: bool,
    include_marketcsgo: bool,
    include_waxpeer: bool,
    include_csfloat: bool,
    include_dmarket: bool,
    include_steam: bool,
    *,
    csfloat_pages: int,
    currency: str,
    dmarket_limit: int,
    steam_sample: int,
    skinport_sell_fee_pct: float,
    skinport_high_tier_sell_fee_pct: float,
    skinport_high_tier_threshold: float,
    skinport_withdraw_fee_pct: float,
    marketcsgo_sell_fee_pct: float,
    marketcsgo_withdraw_fee_pct: float,
    waxpeer_sell_fee_pct: float,
    waxpeer_withdraw_fee_pct: float,
    steam_sell_fee_pct: float,
    steam_cash_ratio: float,
) -> Tuple[List[MarketItem], List[str]]:
    items: List[MarketItem] = []
    notes: List[str] = []

    if include_skinport:
        try:
            fetched = SkinportAdapter(
                currency=currency,
                sell_fee_pct=skinport_sell_fee_pct,
                high_tier_sell_fee_pct=skinport_high_tier_sell_fee_pct,
                high_tier_threshold=skinport_high_tier_threshold,
                withdraw_fee_pct=skinport_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            notes.append(
                f"Skinport: fetched {len(fetched)} items using /v1/items. "
                f"Buy side uses the lowest open listing (min_price). Fees assumed: buy=0.00%, "
                f"sell={skinport_sell_fee_pct:.2%} standard, {skinport_high_tier_sell_fee_pct:.2%} above "
                f"{skinport_high_tier_threshold:.2f} {currency}, withdraw={skinport_withdraw_fee_pct:.2%}. "
                "Sell side stays disabled until recent closed sales are validated from the live sold feed."
            )
        except Exception as exc:
            notes.append(f"Skinport fetch failed: {exc}")

    if include_marketcsgo:
        try:
            fetched = MarketCSGOAdapter(
                currency=currency,
                sell_fee_pct=marketcsgo_sell_fee_pct,
                withdraw_fee_pct=marketcsgo_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            instant_sell_enabled = sum(1 for x in fetched if x.allow_as_sell and (x.sell_reference_price or 0) > 0)
            notes.append(
                f"Market.CSGO: fetched {len(fetched)} items, instant-sell enabled for {instant_sell_enabled}. "
                f"Sell side uses buy_order only; fees assumed: sell={marketcsgo_sell_fee_pct:.2%}, withdraw={marketcsgo_withdraw_fee_pct:.2%}."
            )
        except Exception as exc:
            notes.append(f"Market.CSGO fetch failed: {exc}")

    if include_waxpeer:
        try:
            fetched = WaxpeerAdapter(
                currency=currency,
                allow_as_sell=False,
                sell_fee_pct=waxpeer_sell_fee_pct,
                withdraw_fee_pct=waxpeer_withdraw_fee_pct,
            ).fetch()
            items.extend(fetched)
            notes.append(
                f"Waxpeer: fetched {len(fetched)} items from /v1/prices/snapshot. "
                f"Configured as buy-side only because the snapshot feed exposes lowest listing prices but not a reliable instant-sell bid. "
                f"Fees assumed: sell={waxpeer_sell_fee_pct:.2%}, withdraw={waxpeer_withdraw_fee_pct:.2%}."
            )
        except Exception as exc:
            hint = " Add WAXPEER_API_KEY if the public snapshot endpoint is restricted for your IP/account."
            notes.append(f"Waxpeer fetch failed: {exc}.{hint}")

    if include_csfloat:
        try:
            fetched = CSFloatAdapter(pages=csfloat_pages, steam_cash_ratio=steam_cash_ratio).fetch()
            items.extend(fetched)
            notes.append(f"CSFloat: fetched {len(fetched)} listings.")
        except Exception as exc:
            hint = " Add CSFLOAT_API_KEY if the endpoint requires auth for your account/IP."
            notes.append(f"CSFloat fetch failed: {exc}.{hint}")

    if include_dmarket:
        try:
            adapter = DMarketAdapter()
            if not adapter.enabled():
                notes.append("DMarket skipped: set DMARKET_API_KEY and DMARKET_API_SECRET to enable it.")
            else:
                fetched = adapter.fetch(limit=dmarket_limit)
                items.extend(fetched)
                notes.append(f"DMarket: fetched {len(fetched)} items.")
        except Exception as exc:
            notes.append(f"DMarket fetch failed: {exc}")

    prefiltered_total = len(items)
    items = [item for item in items if is_clean_market_item(item)]
    filtered_out = prefiltered_total - len(items)
    notes.append(
        "Clean-skins-only filter enabled: only base weapon/knife/glove skins are kept; "
        "Souvenir, stickers, charms, patches, agents, cases, capsules and other non-skin/customized listings are excluded."
    )
    if filtered_out > 0:
        notes.append(f"Clean-skins-only filter removed {filtered_out} items after fetch as a final safety pass.")

    if include_steam and items:
        try:
            seed_names = top_unique_names([x for x in items if x.allow_as_buy], steam_sample)
            steam_items = SteamReferenceAdapter(
                currency=currency,
                steam_sell_fee_pct=steam_sell_fee_pct,
                cash_ratio=steam_cash_ratio,
            ).fetch_items(seed_names)
            items.extend(steam_items)
            notes.append(
                f"Steam: fetched {len(steam_items)} sell-reference items from {len(seed_names)} names. "
                f"Assumptions: sell_fee={steam_sell_fee_pct:.2%}, wallet_cash_ratio={steam_cash_ratio:.2f}."
            )
        except Exception as exc:
            notes.append(f"Steam fetch failed: {exc}")

    return items, notes


def conservative_price_override(current: Optional[float], candidate: Optional[float]) -> Optional[float]:
    if candidate is None or candidate <= 0:
        return current
    if current is None or current <= 0:
        return candidate
    return min(current, candidate)


def enrich_with_history(items: List[MarketItem], history_sample: int, currency: str) -> List[str]:
    notes: List[str] = []
    by_market: Dict[str, List[MarketItem]] = {}
    for item in items:
        by_market.setdefault(item.market, []).append(item)

    for market, group in by_market.items():
        sample_names = [x.name for x in sorted(group, key=lambda i: i.liquidity_score, reverse=True)[:history_sample]]
        if market == "Skinport":
            try:
                all_names = [x.name for x in group if x.name]
                history: Dict[str, Dict[str, Any]] = {}
                chunk_size = 100
                adapter = SkinportAdapter(currency=currency)
                for idx in range(0, len(all_names), chunk_size):
                    history.update(adapter.fetch_history(all_names[idx: idx + chunk_size]))
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("median_7d"):
                            item.extra["skinport_history_median_7d"] = h["median_7d"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(
                    f"Skinport history applied to {applied} items. "
                    "History updates volatility and weekly liquidity only; it does not set the Skinport sell price."
                )
            except Exception as exc:
                notes.append(f"Skinport history failed: {exc}")
        elif market == "Market.CSGO":
            try:
                history = MarketCSGOAdapter(currency=currency).fetch_history(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(
                    "Market.CSGO history applied to "
                    f"{applied} items. History updates volatility and weekly liquidity only; "
                    "instant-sell exit is always taken from the current buy_order."
                )
            except Exception as exc:
                notes.append(f"Market.CSGO history failed: {exc}")
        elif market == "CSFloat":
            try:
                history = CSFloatAdapter().fetch_history_via_steam(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("median_7d"):
                            item.sell_reference_price = conservative_price_override(item.sell_reference_price, h["median_7d"])
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                            item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                    else:
                        item.historical_source = item.historical_source or "proxy_from_scm_reference"
                notes.append(
                    f"CSFloat history applied to {applied} items via Steam. "
                    f"Fallback proxy used for {max(0, len(group) - applied)} items. Conservative price override is lower-only."
                )
            except Exception as exc:
                notes.append(f"CSFloat history failed: {exc}")
        elif market == "DMarket":
            try:
                history = DMarketAdapter().fetch_history(sample_names)
                applied = 0
                for item in group:
                    h = history.get(item.name)
                    if h:
                        item.volatility_score = h["volatility"]
                        item.historical_source = h["source"]
                        item.historical_points = h["points"]
                        if h.get("volume_7d"):
                            item.weekly_sales_estimate = h["volume_7d"]
                        item.liquidity_score = combined_liquidity_score(item.market_depth_estimate, item.weekly_sales_estimate)
                        applied += 1
                notes.append(f"DMarket history applied to {applied} items. Weekly-sales-aware liquidity is used where history is available.")
            except Exception as exc:
                notes.append(f"DMarket history failed: {exc}")
        elif market == "Waxpeer":
            notes.append(
                "Waxpeer history skipped: the public snapshot feed is current-price only. Liquidity still uses current market depth, but weekly sales are unavailable on this adapter."
            )
        elif market == "Steam":
            notes.append(
                f"Steam history already embedded for {sum(1 for x in group if x.historical_points)} items; "
                f"remaining items use priceoverview-only references."
            )
    return notes


def serialize_result(result: PortfolioResult) -> Dict[str, Any]:
    items = []
    detailed = []
    for line in result.lines:
        items.append(line.path)
        detailed.append(
            {
                "path": line.path,
                "item_name": line.item_name,
                "buy_link": line.buy_link,
                "sell_link": line.sell_link,
                "buy_market": line.buy_market,
                "sell_market": line.sell_market,
                "quantity": line.quantity,
                "unit_cost": round(line.unit_cost, 2),
                "unit_net_exit": round(line.unit_net_exit, 2),
                "sell_reference_price_used": round(line.sell_reference_price_used, 2),
                "unit_profit": round(line.unit_profit, 2),
                "expected_roi_pct": round(line.expected_roi_pct, 2),
                "risk_adjusted_roi_pct": round(line.risk_adjusted_roi_pct, 2),
                "weekly_sales_limit_used": line.weekly_sales_limit_used,
                "historical_source": line.historical_source,
                "historical_points": line.historical_points,
            }
        )
    return {
        "budget": result.budget,
        "invested": result.invested,
        "expected_profit": result.expected_profit,
        "expected_roi_pct": result.expected_roi_pct,
        "evaluated_opportunities": result.evaluated_opportunities,
        "market_counts": result.market_counts,
        "overlap_stats": result.overlap_stats,
        "items": items,
        "detailed": detailed,
        "notes": result.notes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize CS2 skin buy/sell paths for expected ROI.")
    parser.add_argument("budget", type=float, help="Budget in the chosen currency, e.g. 500")
    parser.add_argument("--currency", default="EUR", help="Preferred currency for public-market adapters. Default: EUR")
    parser.add_argument("--risk-aversion", type=float, default=0.35, help="0..1+; higher = more conservative")
    parser.add_argument("--max-item-share", type=float, default=0.30, help="Max portfolio share per item, 0..1")
    parser.add_argument("--min-roi", type=float, default=1.0, help="Minimum risk-adjusted ROI percent")
    parser.add_argument("--step", type=float, default=1.0, help="Knapsack budget granularity")
    parser.add_argument("--skinport", action="store_true", help="Include Skinport")
    parser.add_argument("--marketcsgo", action="store_true", help="Include Market.CSGO public JSON feeds")
    parser.add_argument("--waxpeer", action="store_true", help="Include Waxpeer price snapshot market feed (may require WAXPEER_API_KEY)")
    parser.add_argument("--steam", action="store_true", help="Include Steam sell-reference market (rate-limited, unofficial)")
    parser.add_argument("--csfloat", action="store_true", help="Include CSFloat (may require CSFLOAT_API_KEY)")
    parser.add_argument("--dmarket", action="store_true", help="Include DMarket if API keys are present")
    parser.add_argument("--csfloat-pages", type=int, default=3, help="How many CSFloat pages to fetch")
    parser.add_argument("--dmarket-limit", type=int, default=100, help="How many DMarket listings to fetch")
    parser.add_argument("--history-sample", type=int, default=120, help="How many top non-Skinport names to validate with short history where per-item history is expensive")
    parser.add_argument("--skinport-live-sales-seconds", type=int, default=0, help="Optional: listen to Skinport live sold events for N seconds and derive a real sell reference from recent purchases (requires pip install skinport)")
    parser.add_argument("--skinport-live-sales-targets", type=int, default=150, help="How many overlapping item names to track on the Skinport live sale feed")
    parser.add_argument("--skinport-live-sales-min-samples", type=int, default=2, help="Minimum number of recent sold events required before overriding the Skinport sell reference")
    parser.add_argument("--steam-sample", type=int, default=60, help="How many top names to query on Steam when enabled")
    parser.add_argument("--skinport-sell-fee-pct", type=float, default=0.06, help="Skinport standard public sell fee")
    parser.add_argument("--skinport-high-tier-sell-fee-pct", type=float, default=0.06, help="Skinport high-tier public sell fee")
    parser.add_argument("--skinport-high-tier-threshold", type=float, default=1000.0, help="Skinport high-tier threshold in the selected currency")
    parser.add_argument("--skinport-withdraw-fee-pct", type=float, default=0.00, help="Skinport payout/withdraw fee")
    parser.add_argument("--marketcsgo-sell-fee-pct", type=float, default=0.02, help="Assumed Market.CSGO sale fee")
    parser.add_argument("--marketcsgo-withdraw-fee-pct", type=float, default=0.00, help="Assumed Market.CSGO withdraw fee")
    parser.add_argument("--waxpeer-sell-fee-pct", type=float, default=0.05, help="Assumed Waxpeer sale fee if you later enable sell-side manually")
    parser.add_argument("--waxpeer-withdraw-fee-pct", type=float, default=0.00, help="Assumed Waxpeer withdraw fee")
    parser.add_argument("--steam-sell-fee-pct", type=float, default=0.15, help="Assumed Steam sell fee")
    parser.add_argument("--steam-cash-ratio", type=float, default=0.72, help="Steam wallet to cash haircut ratio")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    explicit = any([args.skinport, args.marketcsgo, args.waxpeer, args.steam, args.csfloat, args.dmarket])
    include_skinport = args.skinport or not explicit
    include_marketcsgo = args.marketcsgo or not explicit
    include_waxpeer = args.waxpeer
    include_steam = args.steam
    include_csfloat = args.csfloat
    include_dmarket = args.dmarket

    items, notes = collect_items(
        include_skinport,
        include_marketcsgo,
        include_waxpeer,
        include_csfloat,
        include_dmarket,
        include_steam,
        csfloat_pages=args.csfloat_pages,
        currency=args.currency,
        dmarket_limit=args.dmarket_limit,
        steam_sample=args.steam_sample,
        skinport_sell_fee_pct=args.skinport_sell_fee_pct,
        skinport_high_tier_sell_fee_pct=args.skinport_high_tier_sell_fee_pct,
        skinport_high_tier_threshold=args.skinport_high_tier_threshold,
        skinport_withdraw_fee_pct=args.skinport_withdraw_fee_pct,
        marketcsgo_sell_fee_pct=args.marketcsgo_sell_fee_pct,
        marketcsgo_withdraw_fee_pct=args.marketcsgo_withdraw_fee_pct,
        waxpeer_sell_fee_pct=args.waxpeer_sell_fee_pct,
        waxpeer_withdraw_fee_pct=args.waxpeer_withdraw_fee_pct,
        steam_sell_fee_pct=args.steam_sell_fee_pct,
        steam_cash_ratio=args.steam_cash_ratio,
    )
    if not items:
        print(json.dumps({"error": "No market data fetched.", "notes": notes}, ensure_ascii=False, indent=2))
        return 1

    notes.extend(
        apply_skinport_live_sales(
            items,
            seconds=args.skinport_live_sales_seconds,
            currency=args.currency,
            target_limit=args.skinport_live_sales_targets,
            min_samples=args.skinport_live_sales_min_samples,
        )
    )
    notes.extend(enrich_with_history(items, args.history_sample, args.currency))
    market_counts = summarize_market_counts(items)
    overlap_stats = build_overlap_stats(items)

    optimizer = ROIOptimizer(
        budget=args.budget,
        risk_aversion=args.risk_aversion,
        max_item_share=args.max_item_share,
        min_roi_pct=args.min_roi,
        step=args.step,
    )
    opportunities = optimizer.build_opportunities(items)
    result = optimizer.optimize(opportunities)
    result.notes = notes
    result.market_counts = market_counts
    result.overlap_stats = overlap_stats
    payload = serialize_result(result)
    print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
