"""Shared helpers for building synthetic SpringBoard icon states in tests."""

from __future__ import annotations

from typing import Any


def app(bundle_id: str, name: str | None = None) -> dict[str, Any]:
    return {"bundleIdentifier": bundle_id, "displayName": name or bundle_id}


def folder(name: str, apps: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "displayName": name,
        "listType": "folder",
        "iconLists": [apps[i : i + 9] for i in range(0, len(apps), 9)] or [[]],
    }


def state(*pages: list[Any], dock: list[Any] | None = None) -> list[Any]:
    """Build a state list: state[0] is the dock, followed by content pages."""
    return [dock or [], *pages]
