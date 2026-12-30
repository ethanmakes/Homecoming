"""Tests for rule-based categorization, folder construction and saved rules."""

from __future__ import annotations

from conftest import app, folder, state

from homecoming import rules as rules_module
from homecoming.organizer import (
    build_organized_layout,
    categorize_app,
    make_folder,
    summarize_layout,
)


def test_categorize_by_bundle_and_name() -> None:
    assert categorize_app(app("com.tencent.xin", "微信")) == "社交沟通"
    assert categorize_app(app("com.unknown.app", "某某银行")) == "金融支付"
    assert categorize_app(app("com.unknown.app", "完全未知")) == "其他应用"


def test_make_folder_splits_into_subpages_of_nine() -> None:
    apps = [app(f"a{i}") for i in range(10)]

    result = make_folder("测试", apps)

    assert [len(sub) for sub in result["iconLists"]] == [9, 1]


def test_build_layout_never_drops_apps() -> None:
    original = state([app("com.tencent.xin", "微信"), app("com.taobao.taobao4iphone", "淘宝")], dock=[app("com.apple.camera", "相机")])

    built = build_organized_layout(original, keep_dock=True, use_itunes_lookup=False)
    summary = summarize_layout(built)

    assert summary["totalApps"] == 3
    assert built[0] == [app("com.apple.camera", "相机")]
    # No page-1 apps by default: everything goes into folders
    assert built[1][0]["listType"] == "folder"


def test_saved_page1_pins_respect_limit(monkeypatch) -> None:
    apps = [app(f"a{i}") for i in range(5)]
    original = state(apps)
    monkeypatch.setattr(
        rules_module,
        "load_user_rules",
        lambda: {"bundleToFolder": {}, "folderOrder": [], "page1Pinned": [f"a{i}" for i in range(5)]},
    )

    built = build_organized_layout(
        original,
        keep_dock=True,
        page1_max_apps=2,
        use_itunes_lookup=False,
        use_saved_rules=True,
    )

    assert len(built[1]) == 2
    assert summarize_layout(built)["totalApps"] == 5


def test_summarize_layout_counts_folders_and_widgets() -> None:
    layout = state(
        [folder("工具", [app("a"), app("b")]), {"widgetIdentifier": "com.apple.clock", "displayName": "时钟", "gridSize": "small"}],
        dock=[app("d")],
    )

    summary = summarize_layout(layout)

    assert summary["totalApps"] == 3
    assert summary["totalFolders"] == 1
    assert summary["totalWidgets"] == 1
    assert summary["totalPages"] == 1
