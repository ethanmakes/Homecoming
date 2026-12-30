"""Strict Home Screen layout validator and diff calculator."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from homecoming.device import is_app_icon, is_folder, is_widget
from homecoming.organizer import get_app_id

DEFAULT_MAX_DOCK = 4
DEFAULT_MAX_PAGE_ITEMS = 24
DEFAULT_MAX_FOLDER_SUBPAGE = 9


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str]
    warnings: list[str]
    expected_app_count: int
    actual_app_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "errors": self.errors,
            "warnings": self.warnings,
            "expectedAppCount": self.expected_app_count,
            "actualAppCount": self.actual_app_count,
        }


def _collect_app_locations(state: list[Any]) -> tuple[list[str], dict[str, dict[str, str]]]:
    """Return (all_app_ids_in_order, {bundleId: {name, location}}) using bundleIdentifier as key."""
    ids: list[str] = []
    locations: dict[str, dict[str, str]] = {}

    for page_idx, page in enumerate(state):
        page_label = "Dock" if page_idx == 0 else f"第 {page_idx} 页"
        if not isinstance(page, list):
            continue
        for item in page:
            if is_folder(item):
                fname = item.get("displayName") or "文件夹"
                for sub in item.get("iconLists", []):
                    for a in sub:
                        if is_app_icon(a):
                            aid = get_app_id(a)
                            if aid:
                                ids.append(aid)
                                locations.setdefault(
                                    aid,
                                    {
                                        "name": a.get("displayName") or aid,
                                        "location": f"{page_label} / {fname}",
                                    },
                                )
            elif is_app_icon(item):
                aid = get_app_id(item)
                if aid:
                    ids.append(aid)
                    locations.setdefault(
                        aid,
                        {
                            "name": item.get("displayName") or aid,
                            "location": page_label,
                        },
                    )
    return ids, locations


def validate_layout_plan(
    original_state: list[Any],
    new_state: list[Any],
    *,
    max_dock: int = DEFAULT_MAX_DOCK,
    max_page_items: int = DEFAULT_MAX_PAGE_ITEMS,
    max_folder_subpage: int = DEFAULT_MAX_FOLDER_SUBPAGE,
) -> ValidationResult:
    """Validate that new_state preserves every unique app exactly once and fits grid limits."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(new_state, list) or len(new_state) == 0:
        return ValidationResult(False, ["布局数据为空"], [], 0, 0)

    orig_ids, _ = _collect_app_locations(original_state)
    new_ids, _ = _collect_app_locations(new_state)

    orig_unique = set(orig_ids)
    new_counts = Counter(new_ids)
    new_unique = set(new_ids)

    missing = sorted(orig_unique - new_unique)
    extra = sorted(new_unique - orig_unique)
    duplicates = sorted(aid for aid, cnt in new_counts.items() if cnt > 1)

    if missing:
        errors.append(f"遗漏了 {len(missing)} 个 App（例如: {', '.join(missing[:3])}）")
    if extra:
        errors.append(f"包含 {len(extra)} 个设备上不存在的 App ID（例如: {', '.join(extra[:3])}）")
    if duplicates:
        errors.append(f"有 {len(duplicates)} 个 App 重复出现（例如: {', '.join(duplicates[:3])}）")

    # Grid capacity checks
    dock = new_state[0] if isinstance(new_state[0], list) else []
    if len(dock) > max_dock:
        errors.append(f"Dock 栏超过上限（{len(dock)} > {max_dock}）")

    for idx, page in enumerate(new_state[1:], start=1):
        if not isinstance(page, list):
            errors.append(f"第 {idx} 页格式异常")
            continue
        if len(page) > max_page_items:
            warnings.append(f"第 {idx} 页有 {len(page)} 项（超过单页推荐上限 {max_page_items}，iOS 会自动顺延到下一页）")
        for item in page:
            if is_folder(item):
                fname = item.get("displayName") or "文件夹"
                for s_idx, sub in enumerate(item.get("iconLists", []), start=1):
                    if len(sub) > max_folder_subpage:
                        errors.append(f"文件夹「{fname}」第 {s_idx} 子页超过 {max_folder_subpage} 个图标")

    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        expected_app_count=len(orig_unique),
        actual_app_count=len(new_unique),
    )


def compute_layout_diff(original_state: list[Any], new_state: list[Any]) -> dict[str, Any]:
    """Compute a human-readable diff between original_state and new_state for Review Changes."""
    _, orig_loc = _collect_app_locations(original_state)
    _, new_loc = _collect_app_locations(new_state)

    orig_folders = {
        item.get("displayName") or "文件夹"
        for page in original_state[1:]
        for item in page
        if is_folder(item)
    }
    new_folders = {
        item.get("displayName") or "文件夹"
        for page in new_state[1:]
        for item in page
        if is_folder(item)
    }

    moves: list[dict[str, str]] = []
    unchanged = 0
    for aid, info in new_loc.items():
        old_info = orig_loc.get(aid)
        old_where = old_info["location"] if old_info else "新加入"
        new_where = info["location"]
        if old_where == new_where:
            unchanged += 1
        else:
            moves.append(
                {
                    "bundleId": aid,
                    "name": info["name"],
                    "from": old_where,
                    "to": new_where,
                }
            )

    orig_widgets = sum(
        1 for page in original_state for item in page if is_widget(item)
    )
    new_widgets = sum(
        1 for page in new_state for item in page if is_widget(item)
    )

    return {
        "totalApps": len(new_loc),
        "movedCount": len(moves),
        "unchangedCount": unchanged,
        "newFolders": sorted(new_folders - orig_folders),
        "removedFolders": sorted(orig_folders - new_folders),
        "widgetsDropped": max(0, orig_widgets - new_widgets),
        "moves": moves[:120],
        "validation": validate_layout_plan(original_state, new_state).to_dict(),
    }
