"""Tests for the AI organizer: response parsing, zero-loss guard and rescue merging."""

from __future__ import annotations

import pytest
from conftest import app, state

from homecoming import ai_organizer, catalog, rules as rules_module
from homecoming.ai_organizer import (
    AIConfig,
    _parse_json_from_llm,
    build_ai_organized_layout,
)
from homecoming.organizer import summarize_layout


def test_parse_json_handles_fences_and_think_blocks() -> None:
    content = '思考中...\n<think>忽略我</think>\n```json\n{"page1": [0], "folders": [{"name": "工具", "apps": [1]}]}\n```'

    parsed = _parse_json_from_llm(content)

    assert parsed == {"page1": [0], "folders": [{"name": "工具", "apps": [1]}]}


def test_parse_json_tolerates_trailing_commas_and_bare_arrays() -> None:
    assert _parse_json_from_llm('{"folders": [{"name": "A", "apps": [1,],},],}') == {
        "folders": [{"name": "A", "apps": [1]}]
    }
    assert _parse_json_from_llm('[{"name": "A", "apps": [1]}]') == {
        "page1": [],
        "folders": [{"name": "A", "apps": [1]}],
    }


def test_parse_json_invalid_raises() -> None:
    with pytest.raises(Exception):
        _parse_json_from_llm("not json at all")


def _setup_ai(monkeypatch, plan: dict, saved_rules: dict | None = None) -> None:
    monkeypatch.setattr(ai_organizer, "call_llm_for_plan", lambda *a, **k: plan)
    monkeypatch.setattr(catalog, "lookup_app_genres", lambda ids: {})
    monkeypatch.setattr(rules_module, "load_user_rules", lambda: saved_rules)


def test_ai_layout_rescues_missed_apps_into_single_folder(monkeypatch) -> None:
    original = state([app("a", "A"), app("b", "B"), app("c", "C")])
    # Model classifies only "a" and "b" but names the folder 未归类; "c" must be rescued without duplicates
    plan = {"page1": [], "folders": [{"name": "未归类", "apps": [0, 1]}]}
    _setup_ai(monkeypatch, plan)

    built, meta = build_ai_organized_layout(original, AIConfig(), use_itunes_lookup=False)

    folders = built[1]
    assert len(folders) == 1
    assert folders[0]["displayName"] == "未归类"
    ids = sorted(a["bundleIdentifier"] for sub in folders[0]["iconLists"] for a in sub)
    assert ids == ["a", "b", "c"]
    assert meta["rescuedMissed"] == 1


def test_ai_layout_keeps_dock_and_widgets(monkeypatch) -> None:
    widget = {"widgetIdentifier": "com.apple.weather", "displayName": "天气"}
    original = state([app("a", "A"), widget], dock=[app("d", "D")])
    _setup_ai(monkeypatch, {"page1": [], "folders": [{"name": "工具", "apps": [0]}]})

    built, _ = build_ai_organized_layout(
        original, AIConfig(), keep_dock=True, keep_widgets=True, use_itunes_lookup=False
    )

    assert built[0] == [app("d", "D")]
    assert built[-1] == [widget]


def test_ai_layout_respects_page1_limit_with_saved_rules(monkeypatch) -> None:
    original = state([app(f"a{i}") for i in range(4)])
    saved = {
        "bundleToFolder": {},
        "folderOrder": [],
        "page1Pinned": ["a0", "a1", "a2"],
    }
    _setup_ai(monkeypatch, {"page1": [], "folders": [{"name": "工具", "apps": [0, 1, 2, 3]}]}, saved)

    built, _ = build_ai_organized_layout(
        original,
        AIConfig(),
        page1_max_apps=1,
        use_itunes_lookup=False,
        use_saved_rules=True,
    )

    assert len(built[1]) == 1
    assert summarize_layout(built)["totalApps"] == 4


def test_ai_plan_rejects_unknown_indices(monkeypatch) -> None:
    original = state([app("a"), app("b")])
    _setup_ai(
        monkeypatch,
        {"page1": [], "folders": [{"name": "工具", "apps": [0, 99, "missing", 1]}]},
    )

    built, meta = build_ai_organized_layout(original, AIConfig(), use_itunes_lookup=False)

    ids = sorted(
        a["bundleIdentifier"]
        for item in built[1]
        for sub in item["iconLists"]
        for a in sub
    )
    assert ids == ["a", "b"]
    assert meta["rescuedMissed"] == 0


def test_post_with_retry_retries_transient_status(monkeypatch) -> None:
    calls: list[int] = []

    class FakeResp:
        def __init__(self, status: int) -> None:
            self.status_code = status
            self.closed = False

        def close(self) -> None:
            self.closed = True

    def fake_post(*args, **kwargs):
        calls.append(1)
        return FakeResp(503 if len(calls) < 3 else 200)

    monkeypatch.setattr(ai_organizer.requests, "post", fake_post)
    monkeypatch.setattr(ai_organizer.time, "sleep", lambda *_: None)

    resp = ai_organizer._post_with_retry("http://x", {}, {})

    assert resp.status_code == 200
    assert len(calls) == 3
