"""Tests for extracting and summarizing saved user rules."""

from __future__ import annotations

from conftest import app, folder, state

from homecoming.rules import extract_rules_from_state, get_rules_summary, save_user_rules


def test_extract_rules_from_layout() -> None:
    layout = state(
        [app("p1"), folder("工具", [app("a"), app("b")]), folder("社交", [app("c")])],
        dock=[app("d")],
    )

    rules = extract_rules_from_state(layout)

    assert rules["bundleToFolder"] == {"a": "工具", "b": "工具", "c": "社交"}
    assert rules["folderOrder"] == ["工具", "社交"]
    assert rules["page1Pinned"] == ["p1"]


def test_save_and_summarize_rules(tmp_path) -> None:
    rules_path = tmp_path / "user_rules.json"
    layout = state([folder("工具", [app("a"), app("b")])])

    save_user_rules(layout, rules_path=rules_path)
    summary = get_rules_summary(rules_path=rules_path)

    assert summary == {"exists": True, "appCount": 2, "folderCount": 1}


def test_missing_rules_file_returns_empty_summary(tmp_path) -> None:
    summary = get_rules_summary(rules_path=tmp_path / "missing.json")

    assert summary == {"exists": False, "appCount": 0, "folderCount": 0}
