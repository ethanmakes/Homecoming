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

DEFAULT_USER_PROMPT = """【我的画像】
技术从业者，装有大量工具软件与国际应用（如 X、Telegram、Spotify、Chrome 等）。不要按地域或苹果默认全家桶去猜常用 App，严格按 App 的实际功能归类。

【分类原则】
同类功能放一起，避免笼统的「其他/综合」大杂烩，建议拆分为清晰的功能域：
- 社区与社交（社区论坛、即时通讯分开或清晰归类）
- 流媒体与音视频（音乐、视频、直播、播客、播放器）
- 区块链与 Web3（钱包、交易所、行情与链上工具）
- 银行与金融支付（银行、支付、证券、理财、记账）
- 汽车与出行（车机/车控、地图导航、打车、航旅、交管）
- 开发与网络工具（开发调试、终端、代理/VPN、密码安全、系统工具）
- AI 与效率办公（AI 助手、笔记、文档、网盘、翻译、阅读）
- 购物与生活（电商、外卖、快递、智能家居、运动健康）
- 摄影与创作（相机、相册、修图、视频剪辑）
- 游戏（游戏本体与游戏社区）
- 苹果原生（低频系统自带 App 统一收拢）"""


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


def call_llm_for_plan(
    apps_meta: list[dict[str, str]],
    cfg: AIConfig,
    *,
    user_prompt: str = DEFAULT_USER_PROMPT,
    page1_max_apps: int = 0,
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
        "2. 严格依据每个 App 的真实功能（结合名称与 bundle id）及用户分类原则归类，禁止按地区/国籍臆测。\n"
        "3. 同类强功能域放一起（如流媒体、社区、汽车、银行、区块链等各自成组），避免把几十个 App 塞进「其他」。\n"
        f"4. 编号 0 到 {len(apps_meta) - 1} 中的每一个整数必须且只能出现一次，不要遗漏或编造编号。\n"
        "5. 文件夹名称简洁清晰（2~6 个字），只输出 JSON，不要输出任何额外解释。"
    )

    compact_lines = [
        f"{idx} | {a['name']} | {a['id']}"
        for idx, a in enumerate(apps_meta)
    ]
    user_message = (
        f"用户画像与分类偏好：\n{user_prompt}\n\n"
        f"待整理的 App 列表（共 {len(apps_meta)} 个，格式：编号 | 名称 | bundle_id）：\n"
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
    resp = requests.post(endpoint, headers=headers, json=enhanced_payload, timeout=(15, 180), stream=True)
    if resp.status_code == 400:
        resp.close()
        resp = requests.post(endpoint, headers=headers, json=base_payload, timeout=(15, 180), stream=True)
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

    apps_meta = _extract_apps_for_ai(current_state, keep_dock=keep_dock)
    plan = call_llm_for_plan(
        apps_meta,
        cfg,
        user_prompt=user_prompt,
        page1_max_apps=page1_max_apps,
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

    used_ids: set[str] = set()
    page1: list[dict[str, Any]] = []
    for tok in plan.get("page1", []):
        aid = _resolve_id(tok)
        if aid and aid in apps_by_id and aid not in used_ids:
            if len(page1) < page1_max_apps:
                page1.append(apps_by_id[aid])
                used_ids.add(aid)

    folders: list[dict[str, Any]] = []
    for f in plan.get("folders", []):
        if not isinstance(f, dict):
            continue
        fname = str(f.get("name") or f.get("folder") or "未命名").strip()[:16]
        f_apps: list[dict[str, Any]] = []
        for tok in f.get("apps", []):
            aid = _resolve_id(tok)
            if aid and aid in apps_by_id and aid not in used_ids:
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
