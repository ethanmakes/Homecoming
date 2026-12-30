"""Public iTunes Lookup catalog with local caching for accurate App Store genre hints."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

DEFAULT_CATALOG_CACHE = Path("data/itunes_catalog.json")

# Specific genres prioritized over broader primary genres (e.g. Social Networking > Photo & Video)
SPECIFIC_GENRE_PRIORITY: dict[str, int] = {
    "Games": 1,
    "游戏": 1,
    "Social Networking": 2,
    "社交": 2,
    "Finance": 3,
    "财务": 3,
    "Navigation": 4,
    "导航": 4,
    "Travel": 5,
    "旅游": 5,
    "Music": 6,
    "音乐": 6,
    "Developer Tools": 7,
    "开发工具": 7,
    "Shopping": 8,
    "购物": 8,
    "Food & Drink": 9,
    "美食佳饮": 9,
    "Health & Fitness": 10,
    "健康健美": 10,
    "Education": 11,
    "教育": 11,
    "Books": 12,
    "图书": 12,
    "News": 13,
    "新闻": 13,
    "Graphics & Design": 14,
    "图形和设计": 14,
    "Entertainment": 15,
    "娱乐": 15,
    "Productivity": 16,
    "效率": 16,
    "Business": 17,
    "商务": 17,
    "Photo & Video": 18,
    "摄影与录像": 18,
    "Lifestyle": 19,
    "生活": 19,
    "Utilities": 20,
    "工具": 20,
}

GENRE_TO_CN_CATEGORY: dict[str, str] = {
    "Games": "游戏",
    "游戏": "游戏",
    "Social Networking": "社交沟通",
    "社交": "社交沟通",
    "Finance": "金融支付",
    "财务": "金融支付",
    "Navigation": "出行生活",
    "导航": "出行生活",
    "Travel": "出行生活",
    "旅游": "出行生活",
    "Music": "影音娱乐",
    "音乐": "影音娱乐",
    "Entertainment": "影音娱乐",
    "娱乐": "影音娱乐",
    "Shopping": "购物外卖",
    "购物": "购物外卖",
    "Food & Drink": "购物外卖",
    "美食佳饮": "购物外卖",
    "Photo & Video": "摄影修图",
    "摄影与录像": "摄影修图",
    "Graphics & Design": "摄影修图",
    "图形和设计": "摄影修图",
    "Productivity": "AI 与效率",
    "效率": "AI 与效率",
    "Business": "AI 与效率",
    "商务": "AI 与效率",
    "Education": "AI 与效率",
    "教育": "AI 与效率",
    "Books": "AI 与效率",
    "图书": "AI 与效率",
    "Developer Tools": "开发与工具",
    "开发工具": "开发与工具",
    "Utilities": "开发与工具",
    "工具": "开发与工具",
    "Health & Fitness": "出行生活",
    "健康健美": "出行生活",
    "Lifestyle": "出行生活",
    "生活": "出行生活",
    "News": "社交沟通",
    "新闻": "社交沟通",
}


def load_catalog_cache(cache_path: Path = DEFAULT_CATALOG_CACHE) -> dict[str, dict[str, Any]]:
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("无法解析 iTunes 分类缓存 %s: %s", cache_path, exc)
            return {}
    return {}


def save_catalog_cache(cache: dict[str, dict[str, Any]], cache_path: Path = DEFAULT_CATALOG_CACHE) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def pick_best_genre(genres: list[str]) -> str:
    """Pick the most specific genre from an App Store genre list."""
    if not genres:
        return ""
    return min(genres, key=lambda g: SPECIFIC_GENRE_PRIORITY.get(g, 50))


def _batch_lookup(bundle_ids: list[str], country: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    chunk_size = 40
    for i in range(0, len(bundle_ids), chunk_size):
        batch = bundle_ids[i : i + chunk_size]
        try:
            resp = requests.get(
                "https://itunes.apple.com/lookup",
                params={"bundleId": ",".join(batch), "country": country},
                timeout=12,
            )
            if resp.status_code != 200:
                continue
            for item in resp.json().get("results", []):
                bid = item.get("bundleId")
                if not bid:
                    continue
                genres = item.get("genres") or []
                primary = item.get("primaryGenreName") or ""
                if primary and primary not in genres:
                    genres.append(primary)
                desc = (item.get("description") or "").replace("\n", " ").strip()
                found[bid] = {
                    "genres": genres,
                    "bestGenre": pick_best_genre(genres) or primary,
                    "hint": desc[:60],
                }
        except Exception as exc:
            logger.debug("iTunes 分类批量查询失败: %s", exc)
            continue
    return found


def lookup_app_genres(
    bundle_ids: list[str],
    cache_path: Path = DEFAULT_CATALOG_CACHE,
    allow_network: bool = True,
) -> dict[str, dict[str, Any]]:
    """Lookup App Store genres for bundle IDs using local cache + public iTunes API."""
    cache = load_catalog_cache(cache_path)
    missing = [
        bid
        for bid in bundle_ids
        if bid and not bid.startswith("com.apple.") and bid not in cache
    ]

    if missing and allow_network:
        # Query CN store first, then US store for international apps not on CN store
        cn_hits = _batch_lookup(missing, "cn")
        cache.update(cn_hits)
        still_missing = [bid for bid in missing if bid not in cn_hits]
        if still_missing:
            us_hits = _batch_lookup(still_missing, "us")
            cache.update(us_hits)
            # Cache misses as empty so we don't repeatedly re-query unavailable/TestFlight apps
            for bid in still_missing:
                if bid not in us_hits:
                    cache[bid] = {"genres": [], "bestGenre": "", "hint": ""}
        save_catalog_cache(cache, cache_path)

    return cache


def map_genre_to_category(genres: list[str]) -> str | None:
    """Map App Store genres (specific-first) to a Homecoming default folder category."""
    if not genres:
        return None
    ordered = sorted(genres, key=lambda g: SPECIFIC_GENRE_PRIORITY.get(g, 50))
    for g in ordered:
        if g in GENRE_TO_CN_CATEGORY:
            return GENRE_TO_CN_CATEGORY[g]
    return None
