"""LLM-powered iOS Home Screen organizer (OpenAI-compatible API)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from homecoming.device import is_app_icon, is_folder, is_widget
from homecoming.organizer import extract_all_items, get_app_id, make_folder

DEFAULT_AI_CONFIG_PATH = Path("data/ai_config.json")

DEFAULT_USER_PROMPT = (
    "结合我原来第 1 页的常用习惯，挑选最常用的核心 App 放在第 1 页；"
    "其余所有 App 按清晰实用的中文场景分类建文件夹（控制在 8~12 个文件夹内），"
    "尽量把每个 App 都精准归类，不要把大量 App 堆进「其他」。"
)


@dataclass
class AIConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"

    def to_dict(self) -> dict[str, str]:
        return {
            "base_url": self.base_url,
            "api_key": self.api_key,
            "model": self.model,
        }


def load_ai_config(config_path: Path = DEFAULT_AI_CONFIG_PATH) -> AIConfig:
    """Load local AI configuration from data/ai_config.json or environment variables."""
    cfg = AIConfig(
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        api_key=os.getenv("OPENAI_API_KEY", ""),
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    )
    if config_path.exists():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            cfg.base_url = raw.get("base_url") or cfg.base_url
            cfg.api_key = raw.get("api_key") or cfg.api_key
            cfg.model = raw.get("model") or cfg.model
        except Exception:
            pass
    return cfg


def save_ai_config(cfg: AIConfig, config_path: Path = DEFAULT_AI_CONFIG_PATH) -> None:
    """Persist local AI configuration into gitignored data/ directory."""
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _extract_apps_with_origin(state: list[Any], keep_dock: bool) -> list[dict[str, Any]]:
    """Build a compact list of non-dock apps with their original page number."""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _walk(items: list[Any], page_num: int) -> None:
        for item in items:
            if is_folder(item):
                for sub in item.get("iconLists", []):
                    _walk(sub, page_num)
            elif is_app_icon(item):
                aid = get_app_id(item)
                if not aid or aid in seen:
                    continue
                seen.add(aid)
                result.append(
                    {
                        "id": aid,
                        "name": item.get("displayName") or aid,
                        "page": page_num,
                    }
                )

    start_idx = 1 if keep_dock else 0
    for idx in range(start_idx, len(state)):
        _walk(state[idx], idx)
    return result


def _parse_json_from_llm(content: str) -> dict[str, Any]:
    """Parse JSON object from LLM response, stripping markdown fences if present."""
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def call_llm_for_plan(
    apps_meta: list[dict[str, Any]],
    cfg: AIConfig,
    *,
    user_prompt: str = DEFAULT_USER_PROMPT,
    page1_max_apps: int = 16,
) -> dict[str, Any]:
    """Call an OpenAI-compatible chat completions endpoint to classify apps."""
    if not cfg.api_key and "localhost" not in cfg.base_url and "127.0.0.1" not in cfg.base_url:
        raise ValueError("请先填写 API Key（本地 Ollama 除外）")

    system_prompt = (
        "你是一个专业的 iOS 桌面整理专家。你会收到用户手机上所有待整理的 App 列表"
        "（每项包含 id、name 和用户当前所在页码 page，其中 page=1 的通常是用户原本常用的 App）。\n"
        "请严格返回一个合法的 JSON 对象，格式如下：\n"
        "{\n"
        '  "page1": ["bundle.id.1", ...],\n'
        '  "folders": [\n'
        '    {"name": "文件夹中文名", "apps": ["bundle.id.2", ...]}\n'
        "  ]\n"
        "}\n"
        "严格要求：\n"
        f"1. page1 最多放 {page1_max_apps} 个最常用的 App id。\n"
        "2. 列表中每一个 App id 必须且只能出现一次（要么在 page1，要么在某个 folder 的 apps 中）。\n"
        "3. 只能使用输入里存在的 id，绝对不要编造或修改 id。\n"
        "4. 文件夹名称简洁美观（2~5个中文字），不要输出除 JSON 以外的任何文字。"
    )

    user_message = (
        f"用户整理偏好：{user_prompt}\n\n"
        f"待整理的 App 列表（共 {len(apps_meta)} 个）：\n"
        f"{json.dumps(apps_meta, ensure_ascii=False)}"
    )

    endpoint = cfg.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    payload: dict[str, Any] = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": 0.2,
    }

    resp = requests.post(endpoint, headers=headers, json=payload, timeout=120)
    if resp.status_code >= 400:
        raise RuntimeError(f"AI 接口返回错误 ({resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    return _parse_json_from_llm(content)


def build_ai_organized_layout(
    current_state: list[Any],
    cfg: AIConfig,
    *,
    user_prompt: str = DEFAULT_USER_PROMPT,
    keep_dock: bool = True,
    page1_max_apps: int = 16,
    keep_widgets: bool = False,
) -> tuple[list[Any], dict[str, Any]]:
    """Use AI to organize the layout while guaranteeing zero lost or hallucinated apps."""
    dock_apps, other_apps, widgets = extract_all_items(current_state)
    if not keep_dock:
        other_apps = dock_apps + other_apps
        dock_apps = []

    apps_by_id: dict[str, dict[str, Any]] = {}
    anon_apps: list[dict[str, Any]] = []
    for app in other_apps:
        aid = get_app_id(app)
        if aid:
            apps_by_id[aid] = app
        else:
            anon_apps.append(app)

    apps_meta = _extract_apps_with_origin(current_state, keep_dock=keep_dock)
    plan = call_llm_for_plan(
        apps_meta,
        cfg,
        user_prompt=user_prompt,
        page1_max_apps=page1_max_apps,
    )

    used_ids: set[str] = set()
    page1: list[dict[str, Any]] = []
    for aid in plan.get("page1", []):
        if isinstance(aid, str) and aid in apps_by_id and aid not in used_ids:
            if len(page1) < page1_max_apps:
                page1.append(apps_by_id[aid])
                used_ids.add(aid)

    folders: list[dict[str, Any]] = []
    for f in plan.get("folders", []):
        if not isinstance(f, dict):
            continue
        fname = str(f.get("name") or "未命名").strip()[:16]
        f_apps: list[dict[str, Any]] = []
        for aid in f.get("apps", []):
            if isinstance(aid, str) and aid in apps_by_id and aid not in used_ids:
                f_apps.append(apps_by_id[aid])
                used_ids.add(aid)
        if f_apps:
            folders.append(make_folder(fname, f_apps))

    # Safety guard: rescue any apps omitted by the LLM so zero apps are ever dropped
    missed = [app for aid, app in apps_by_id.items() if aid not in used_ids] + anon_apps
    if missed:
        folders.append(make_folder("未归类", missed))

    new_state: list[Any] = [dock_apps]
    if page1:
        new_state.append(page1)
    if folders:
        for i in range(0, len(folders), 20):
            new_state.append(folders[i : i + 20])
    if keep_widgets and widgets:
        new_state.append(widgets)

    meta = {
        "aiAssigned": len(used_ids),
        "rescuedMissed": len(missed),
        "folderCount": len(folders),
    }
    return new_state, meta
