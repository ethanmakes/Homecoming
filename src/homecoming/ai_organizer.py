"""LLM-powered iOS Home Screen organizer (OpenAI-compatible API)."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from homecoming.device import is_app_icon, is_folder, is_widget
from homecoming.organizer import extract_all_items, get_app_id, make_folder

logger = logging.getLogger(__name__)

DEFAULT_AI_CONFIG_PATH = Path("data/ai_config.json")

DEFAULT_USER_PROMPT = """【使用习惯（可按需补充你的个人偏好）】
严格根据每个 App 的实际功能进行归类，不要按地区或苹果出厂默认布局去臆测常用 App。

【分类原则】
- 强功能域归类：同类功能的 App 放进同一个文件夹，命名简洁直观。
- 避免大杂烩：尽量不要把大量 App 堆进「其他」或「综合工具」；某类 App 数量较多时请单独建文件夹。
- 粒度适中：根据实际安装的 App 动态决定分类，避免过于零碎的单个 App 文件夹。

【参考分类维度（按实际安装情况灵活增删）】
- 即时通讯与社区社交
- 音乐播客与视频流媒体
- AI 与效率办公（笔记、文档、网盘、阅读）
- 金融支付与银行理财
- 购物消费与本地生活
- 出行导航与航旅交通
- 摄影修图与内容创作
- 实用工具与系统原生
- 游戏"""


@dataclass
class AIConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    user_prompt: str = DEFAULT_USER_PROMPT
    keep_dock: bool = True
    page1_max_apps: int = 0
    keep_widgets: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "api_key": self.api_key,
            "model": self.model,
            "user_prompt": self.user_prompt,
            "keep_dock": self.keep_dock,
            "page1_max_apps": self.page1_max_apps,
            "keep_widgets": self.keep_widgets,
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
            cfg.api_key = raw.get("api_key", cfg.api_key)
            cfg.model = raw.get("model") or cfg.model
            if "user_prompt" in raw and raw["user_prompt"] is not None:
                cfg.user_prompt = raw["user_prompt"]
            if "keep_dock" in raw:
                cfg.keep_dock = bool(raw["keep_dock"])
            if "page1_max_apps" in raw:
                cfg.page1_max_apps = int(raw["page1_max_apps"])
            if "keep_widgets" in raw:
                cfg.keep_widgets = bool(raw["keep_widgets"])
        except Exception as exc:
            logger.warning("无法解析 AI 配置文件 %s，已回退默认配置: %s", config_path, exc)
    return cfg


def save_ai_config(cfg: AIConfig, config_path: Path = DEFAULT_AI_CONFIG_PATH) -> None:
    """Persist local AI configuration into gitignored data/ directory."""
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _extract_apps_for_ai(state: list[Any], keep_dock: bool) -> list[dict[str, str]]:
    """Build a compact list of non-dock apps (id + display name) without page-1 bias."""
    result: list[dict[str, str]] = []
    seen: set[str] = set()

    def _walk(items: list[Any]) -> None:
        for item in items:
            if is_folder(item):
                for sub in item.get("iconLists", []):
                    _walk(sub)
            elif is_app_icon(item):
                aid = get_app_id(item)
                if not aid or aid in seen:
                    continue
                seen.add(aid)
                result.append(
                    {
                        "id": aid,
                        "name": item.get("displayName") or aid,
                    }
                )

    start_idx = 1 if keep_dock else 0
    for idx in range(start_idx, len(state)):
        _walk(state[idx])
    return result


def _parse_json_from_llm(content: str) -> dict[str, Any]:
    """Parse JSON object/array from LLM response, tolerating think blocks and fences."""
    text = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
    fence = re.search(r"```(?:json)?\s*([\{\[].*?[\}\]])\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        obj_start = text.find("{")
        arr_start = text.find("[")
        starts = [p for p in (obj_start, arr_start) if p != -1]
        if starts:
            start = min(starts)
            end_char = "}" if text[start] == "{" else "]"
            end = text.rfind(end_char)
            if end > start:
                text = text[start : end + 1]
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r",\s*([}\]])", r"\1", text)
    parsed = json.loads(text, strict=False)
    if isinstance(parsed, list):
        return {"page1": [], "folders": parsed}
    return parsed


def _post_with_retry(
    endpoint: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    *,
    max_attempts: int = 3,
    timeout: tuple[int, int] = (15, 180),
) -> requests.Response:
    """POST to the chat endpoint, retrying transient network errors and 429/5xx responses."""
    retryable = {429, 500, 502, 503, 504}
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout, stream=True)
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_exc = exc
        else:
            if resp.status_code not in retryable or attempt == max_attempts - 1:
                return resp
            resp.close()
            last_exc = None
        if attempt < max_attempts - 1:
            time.sleep(2**attempt)
    raise RuntimeError(f"AI 接口请求失败: {last_exc}")


def call_llm_for_plan(
    apps_meta: list[dict[str, str]],
    cfg: AIConfig,
    *,
    user_prompt: str = DEFAULT_USER_PROMPT,
    page1_max_apps: int = 0,
    existing_folders: list[str] | None = None,
) -> dict[str, Any]:
    """Call an OpenAI-compatible endpoint using compact numeric indices and SSE streaming."""
    base = cfg.base_url.strip().rstrip("/")
    if not base:
        raise ValueError("请先填写 API Base URL")
    endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    page1_rule = (
        "1. page1 必须为空数组 []，所有 App 编号全部归类进 folders。\n"
        if page1_max_apps <= 0
        else (
            f"1. page1 最多放 {page1_max_apps} 个 App 编号，且只放用户在偏好中明确点名或高确定性符合其画像的核心 App；"
            "不要盲目放苹果出厂全家桶，也不要按地域臆测。\n"
        )
    )

    folder_hint = ""
    if existing_folders:
        folder_hint = (
            f"6. 用户已有以下常用文件夹：{', '.join(existing_folders)}。"
            "请优先把新 App 归入最匹配的已有文件夹名中，仅在都不合适时才新建文件夹。\n"
        )

    system_prompt = (
        "你是一个严谨的 iOS 桌面信息架构师。你会收到带数字编号（0 开始）的 App 列表以及用户的画像与分类原则。\n"
        "请严格返回一个合法的 JSON 对象，只使用数字编号（整数）代表 App，格式如下：\n"
        "{\n"
        '  "page1": [0, 3],\n'
        '  "folders": [\n'
        '    {"name": "文件夹名", "apps": [1, 2, 4]}\n'
        "  ]\n"
        "}\n"
        "严格约束：\n"
        f"{page1_rule}"
        "2. 严格依据每个 App 的真实功能（结合名称、bundle id 与 App Store 官方分类）及用户分类原则归类，禁止按地区/国籍臆测。\n"
        "3. 同类强功能域放一起（例如社交通讯、影音流媒体、效率工具、金融支付、出行导航等各自成组），避免把几十个 App 塞进「其他」。\n"
        f"4. 编号 0 到 {len(apps_meta) - 1} 中的每一个整数必须且只能出现一次，不要遗漏或编造编号。\n"
        "5. 文件夹名称简洁清晰（2~6 个字），只输出 JSON，不要输出任何额外解释。\n"
        f"{folder_hint}"
    )

    compact_lines = []
    for idx, a in enumerate(apps_meta):
        genre_part = f" | {a['genre']}" if a.get("genre") else ""
        compact_lines.append(f"{idx} | {a['name']} | {a['id']}{genre_part}")

    user_message = (
        f"用户画像与分类偏好：\n{user_prompt}\n\n"
        f"待整理的 App 列表（共 {len(apps_meta)} 个，格式：编号 | 名称 | bundle_id | 官方分类）：\n"
        + "\n".join(compact_lines)
    )

    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    base_payload: dict[str, Any] = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": 0.2,
        "stream": True,
    }

    # Disable slow hidden thinking when supported (e.g. Qwen / MaaS gateways),
    # with automatic fallback to standard OpenAI payload if the endpoint rejects extra fields.
    enhanced_payload = {
        **base_payload,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }
    resp = _post_with_retry(endpoint, headers, enhanced_payload)
    if resp.status_code in (400, 422):
        # Some gateways reject unknown fields (422) or unsupported options (400)
        resp.close()
        resp = _post_with_retry(endpoint, headers, base_payload)
    if resp.status_code >= 400:
        err_text = resp.content.decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"AI 接口返回错误 ({resp.status_code}): {err_text}")

    content_type = (resp.headers.get("content-type") or "").lower()
    if "text/event-stream" in content_type or "stream" in content_type:
        chunks: list[str] = []
        for raw_bytes in resp.iter_lines(decode_unicode=False):
            if not raw_bytes:
                continue
            line = raw_bytes.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                evt = json.loads(data_str)
                choices = evt.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                piece = delta.get("content")
                if piece:
                    chunks.append(piece)
            except Exception:
                continue
        content = "".join(chunks)
    else:
        data = json.loads(resp.content.decode("utf-8", errors="replace"))
        content = data["choices"][0]["message"]["content"]

    if not content.strip():
        raise RuntimeError("AI 返回了空内容，请检查模型名称或稍后重试")
    return _parse_json_from_llm(content)


def build_ai_organized_layout(
    current_state: list[Any],
    cfg: AIConfig,
    *,
    user_prompt: str = DEFAULT_USER_PROMPT,
    keep_dock: bool = True,
    page1_max_apps: int = 0,
    keep_widgets: bool = False,
    use_itunes_lookup: bool = True,
    use_saved_rules: bool = False,
) -> tuple[list[Any], dict[str, Any]]:
    """Use AI to organize the layout while guaranteeing zero lost or hallucinated apps."""
    from homecoming.catalog import lookup_app_genres
    from homecoming.rules import load_user_rules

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

    saved_rules = load_user_rules() if use_saved_rules else None
    saved_map: dict[str, str] = (saved_rules or {}).get("bundleToFolder", {})
    saved_order: list[str] = (saved_rules or {}).get("folderOrder", [])
    saved_page1: list[str] = (saved_rules or {}).get("page1Pinned", [])

    used_ids: set[str] = set()
    page1: list[dict[str, Any]] = []
    folder_buckets: dict[str, list[dict[str, Any]]] = {fn: [] for fn in saved_order}

    if saved_rules:
        for aid in saved_page1:
            if len(page1) >= page1_max_apps:
                break
            if aid in apps_by_id and aid not in used_ids:
                page1.append(apps_by_id[aid])
                used_ids.add(aid)
        for aid, fname in saved_map.items():
            if aid in apps_by_id and aid not in used_ids:
                folder_buckets.setdefault(fname, []).append(apps_by_id[aid])
                used_ids.add(aid)

    # Only send unassigned apps to the LLM
    all_apps_meta = _extract_apps_for_ai(current_state, keep_dock=keep_dock)
    apps_meta = [a for a in all_apps_meta if a["id"] not in used_ids]

    itunes_enriched = 0
    if use_itunes_lookup and apps_meta:
        cache = lookup_app_genres([a["id"] for a in apps_meta])
        for a in apps_meta:
            info = cache.get(a["id"])
            if info and info.get("bestGenre"):
                a["genre"] = info["bestGenre"]
                itunes_enriched += 1

    ai_assigned = 0
    if apps_meta:
        remaining_p1 = max(0, page1_max_apps - len(page1))
        plan = call_llm_for_plan(
            apps_meta,
            cfg,
            user_prompt=user_prompt,
            page1_max_apps=remaining_p1,
            existing_folders=list(folder_buckets.keys()) if folder_buckets else None,
        )

        def _resolve_id(token: Any) -> str | None:
            if isinstance(token, int) and 0 <= token < len(apps_meta):
                return apps_meta[token]["id"]
            if isinstance(token, str):
                s = token.strip()
                if s.isdigit():
                    idx = int(s)
                    if 0 <= idx < len(apps_meta):
                        return apps_meta[idx]["id"]
                if s in apps_by_id:
                    return s
            return None

        for tok in plan.get("page1", []):
            aid = _resolve_id(tok)
            if aid and aid in apps_by_id and aid not in used_ids:
                if len(page1) < page1_max_apps:
                    page1.append(apps_by_id[aid])
                    used_ids.add(aid)
                    ai_assigned += 1

        for f in plan.get("folders", []):
            if not isinstance(f, dict):
                continue
            fname = str(f.get("name") or f.get("folder") or "未命名").strip()[:16]
            for tok in f.get("apps", []):
                aid = _resolve_id(tok)
                if aid and aid in apps_by_id and aid not in used_ids:
                    folder_buckets.setdefault(fname, []).append(apps_by_id[aid])
                    used_ids.add(aid)
                    ai_assigned += 1

    # Safety guard: rescue any apps omitted by the LLM so zero apps are ever dropped.
    # Reuse an existing "未归类" folder if the model already created one to avoid duplicates.
    missed = [app for aid, app in apps_by_id.items() if aid not in used_ids] + anon_apps
    if missed:
        folder_buckets.setdefault("未归类", []).extend(missed)

    folders: list[dict[str, Any]] = [
        make_folder(fname, f_apps)
        for fname, f_apps in folder_buckets.items()
        if f_apps
    ]

    new_state: list[Any] = [dock_apps]
    if page1:
        new_state.append(page1)
    if folders:
        for i in range(0, len(folders), 20):
            new_state.append(folders[i : i + 20])
    if keep_widgets and widgets:
        new_state.append(widgets)

    meta = {
        "aiAssigned": ai_assigned,
        "rulesMatched": len(used_ids) - ai_assigned,
        "itunesEnriched": itunes_enriched,
        "rescuedMissed": len(missed),
        "folderCount": len(folders),
    }
    return new_state, meta
