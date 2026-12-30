"""Persist and apply user's personal folder rules ('Make this layout my rules')."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from homecoming.device import is_app_icon, is_folder
from homecoming.organizer import get_app_id

DEFAULT_USER_RULES_PATH = Path("data/user_rules.json")


def extract_rules_from_state(state: list[Any]) -> dict[str, Any]:
    """Extract bundleId -> folderName mapping and folder order from a layout."""
    bundle_to_folder: dict[str, str] = {}
    folder_order: list[str] = []
    page1_pinned: list[str] = []

    for page_idx, page in enumerate(state[1:], start=1):
        if not isinstance(page, list):
            continue
        for item in page:
            if is_folder(item):
                fname = (item.get("displayName") or "文件夹").strip()
                if fname not in folder_order:
                    folder_order.append(fname)
                for sub in item.get("iconLists", []):
                    for a in sub:
                        if is_app_icon(a):
                            aid = get_app_id(a)
                            if aid:
                                bundle_to_folder[aid] = fname
            elif is_app_icon(item) and page_idx == 1:
                aid = get_app_id(item)
                if aid:
                    page1_pinned.append(aid)

    return {
        "bundleToFolder": bundle_to_folder,
        "folderOrder": folder_order,
        "page1Pinned": page1_pinned,
    }


def save_user_rules(state: list[Any], rules_path: Path = DEFAULT_USER_RULES_PATH) -> dict[str, Any]:
    rules = extract_rules_from_state(state)
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    rules_path.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    return rules


def load_user_rules(rules_path: Path = DEFAULT_USER_RULES_PATH) -> dict[str, Any] | None:
    if not rules_path.exists():
        return None
    try:
        return json.loads(rules_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_rules_summary(rules_path: Path = DEFAULT_USER_RULES_PATH) -> dict[str, Any]:
    rules = load_user_rules(rules_path)
    if not rules:
        return {"exists": False, "appCount": 0, "folderCount": 0}
    return {
        "exists": True,
        "appCount": len(rules.get("bundleToFolder", {})) + len(rules.get("page1Pinned", [])),
        "folderCount": len(rules.get("folderOrder", [])),
    }
