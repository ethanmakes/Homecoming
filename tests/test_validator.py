"""Tests for layout validation and diff computation."""

from __future__ import annotations

from conftest import app, folder, state

from homecoming.validator import compute_layout_diff, validate_layout_plan


def test_valid_layout_passes() -> None:
    original = state([app("a"), app("b")], dock=[app("d")])
    new = state([folder("工具", [app("a"), app("b")])], dock=[app("d")])

    result = validate_layout_plan(original, new)

    assert result.valid
    assert result.errors == []
    assert result.expected_app_count == 3
    assert result.actual_app_count == 3


def test_missing_app_is_an_error() -> None:
    original = state([app("a"), app("b")])
    new = state([folder("工具", [app("a")])])

    result = validate_layout_plan(original, new)

    assert not result.valid
    assert any("遗漏" in e for e in result.errors)


def test_duplicate_and_unknown_apps_are_errors() -> None:
    original = state([app("a"), app("b")])
    new = state([app("a"), app("a"), app("ghost")])

    result = validate_layout_plan(original, new)

    assert not result.valid
    joined = " ".join(result.errors)
    assert "重复" in joined
    assert "不存在" in joined


def test_dock_and_folder_limits() -> None:
    original = state([app(f"a{i}") for i in range(10)])
    oversized_folder = {
        "displayName": "大文件夹",
        "listType": "folder",
        "iconLists": [[app(f"a{i}") for i in range(10)]],
    }
    new = state([oversized_folder], dock=[app(f"d{i}") for i in range(5)])

    result = validate_layout_plan(original, new)

    assert not result.valid
    assert any("Dock" in e for e in result.errors)
    assert any("子页" in e for e in result.errors)


def test_empty_layout_is_rejected() -> None:
    result = validate_layout_plan(state([app("a")]), [])

    assert not result.valid


def test_diff_reports_moves_and_folders() -> None:
    original = state([app("a"), app("b")])
    new = state([folder("工具", [app("a"), app("b")])])

    diff = compute_layout_diff(original, new)

    assert diff["movedCount"] == 2
    assert diff["unchangedCount"] == 0
    assert diff["newFolders"] == ["工具"]
    assert diff["validation"]["valid"] is True
