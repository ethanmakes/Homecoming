"""Local FastAPI backend and pywebview desktop shell for Homecoming."""

from __future__ import annotations

import asyncio
import copy
import datetime
import json
import logging
import socket
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from homecoming.ai_organizer import (
    DEFAULT_USER_PROMPT,
    AIConfig,
    build_ai_organized_layout,
    load_ai_config,
    save_ai_config,
)
from homecoming.device import (
    DEFAULT_BACKUP_DIR,
    apply_icon_state,
    backup_icon_state,
    get_icon_png,
    get_icon_state,
    get_latest_pre_apply_backup,
    list_backups,
    list_devices,
    load_plist_state,
    restore_icon_state,
    validate_backup_state,
)
from homecoming.organizer import (
    build_organized_layout,
    extract_all_items,
    get_app_id,
    make_folder,
    summarize_layout,
)
from homecoming.rules import get_rules_summary, save_user_rules
from homecoming.validator import compute_layout_diff, validate_layout_plan

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
EXPORT_DIR = Path("exports")

app = FastAPI(title="Homecoming")

_session_cache: dict[str, Any] = {
    "current_state": None,
    "preview_state": None,
}


def _set_current_state(state: list[Any]) -> None:
    """Store the latest device state and drop any preview derived from an older one."""
    _session_cache["current_state"] = state
    _session_cache["preview_state"] = None


class OrganizeRequest(BaseModel):
    keep_dock: bool = True
    page1_max_apps: int = 0
    keep_widgets: bool = False
    use_itunes_lookup: bool = True
    use_saved_rules: bool = False


class AIOrganizeRequest(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    user_prompt: str = DEFAULT_USER_PROMPT
    keep_dock: bool = True
    page1_max_apps: int = 0
    keep_widgets: bool = False
    use_itunes_lookup: bool = True
    use_saved_rules: bool = False


class RestoreRequest(BaseModel):
    filename: str


class UpdatePreviewRequest(BaseModel):
    summary: dict[str, Any]


class SaveRulesRequest(BaseModel):
    source: str = "preview"  # "preview" or "current"


class ExportRequest(BaseModel):
    source: str = "current"  # "current" or "preview"


async def _require_current_state() -> list[Any]:
    """Return cached device state, fetching it from the device if needed."""
    current = _session_cache.get("current_state")
    if current is None:
        try:
            current = await get_icon_state()
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"请先连接设备: {e}") from e
        _set_current_state(current)
    return current


def _rebuild_plist_from_summary(
    reference_state: list[Any], summary: dict[str, Any]
) -> list[Any]:
    """Reconstruct a lossless SpringBoard plist state from an edited UI summary."""
    dock_apps, other_apps, _ = extract_all_items(reference_state)
    icon_lookup: dict[str, dict[str, Any]] = {}
    for app in dock_apps + other_apps:
        aid = get_app_id(app)
        if aid and aid not in icon_lookup:
            icon_lookup[aid] = copy.deepcopy(app)

    new_state: list[Any] = []
    pages = summary.get("pages") or []
    for p_idx, page in enumerate(pages):
        page_items: list[Any] = []
        for item in page.get("items") or []:
            itype = item.get("type")
            if itype == "folder":
                f_apps = []
                for sub in item.get("apps") or []:
                    bid = sub.get("bundleId")
                    if bid and bid in icon_lookup:
                        f_apps.append(copy.deepcopy(icon_lookup[bid]))
                if f_apps:
                    fname = str(item.get("name") or "文件夹").strip()[:20]
                    page_items.append(make_folder(fname, f_apps))
            elif itype == "app":
                bid = item.get("bundleId")
                if bid and bid in icon_lookup:
                    page_items.append(copy.deepcopy(icon_lookup[bid]))
        # Keep dock even if empty, drop completely empty trailing pages
        if p_idx == 0 or page_items:
            new_state.append(page_items)

    if not new_state:
        new_state = [[]]
    return new_state


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/logo.png")
@app.get("/favicon.ico")
async def logo() -> Response:
    logo_path = STATIC_DIR / "logo.png"
    if not logo_path.exists():
        raise HTTPException(status_code=404, detail="Logo not found")
    return Response(content=logo_path.read_bytes(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/devices")
async def api_devices() -> dict[str, Any]:
    devices = await list_devices()
    return {
        "devices": [
            {
                "udid": d.udid,
                "name": d.name,
                "productType": d.product_type,
                "iosVersion": d.ios_version,
                "connectionType": d.connection_type,
            }
            for d in devices
        ]
    }


@app.get("/api/state")
async def api_state() -> dict[str, Any]:
    try:
        state = await get_icon_state()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"无法读取设备桌面: {e}") from e
    _set_current_state(state)
    return {
        "summary": summarize_layout(state),
        "hasUndoWrite": get_latest_pre_apply_backup(DEFAULT_BACKUP_DIR) is not None,
        "rules": get_rules_summary(),
    }


@app.get("/api/backups")
async def api_backups() -> dict[str, Any]:
    return {
        "backups": list_backups(DEFAULT_BACKUP_DIR),
        "hasUndoWrite": get_latest_pre_apply_backup(DEFAULT_BACKUP_DIR) is not None,
    }


@app.get("/api/backups/preview")
async def api_backup_preview(filename: str) -> dict[str, Any]:
    target = (DEFAULT_BACKUP_DIR / filename).resolve()
    if not target.exists() or target.parent != DEFAULT_BACKUP_DIR.resolve():
        raise HTTPException(status_code=404, detail="找不到指定的备份文件")
    try:
        state = load_plist_state(target)
        validate_backup_state(state)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"备份文件无效: {e}") from e
    stat = target.stat()
    return {
        "filename": target.name,
        "modified": datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "summary": summarize_layout(state),
    }


@app.post("/api/backup")
async def api_backup() -> dict[str, Any]:
    try:
        path = await backup_icon_state(backup_dir=DEFAULT_BACKUP_DIR, label="manual")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"备份失败: {e}") from e
    return {"ok": True, "filename": path.name, "backups": list_backups(DEFAULT_BACKUP_DIR)}


@app.get("/api/ai/config")
async def api_get_ai_config() -> dict[str, Any]:
    cfg = load_ai_config()
    return {
        **cfg.to_dict(),
        "default_prompt": DEFAULT_USER_PROMPT,
    }


@app.post("/api/ai/config")
async def api_save_ai_config(req: AIOrganizeRequest) -> dict[str, Any]:
    cfg = AIConfig(
        base_url=req.base_url.strip() or "https://api.openai.com/v1",
        api_key=req.api_key.strip(),
        model=req.model.strip() or "gpt-4o-mini",
        user_prompt=req.user_prompt,
        keep_dock=req.keep_dock,
        page1_max_apps=req.page1_max_apps,
        keep_widgets=req.keep_widgets,
    )
    save_ai_config(cfg)
    return {"ok": True}


@app.post("/api/ai/preview")
async def api_ai_preview(req: AIOrganizeRequest) -> dict[str, Any]:
    current = _session_cache.get("current_state")
    if current is None:
        try:
            current = await get_icon_state()
            _set_current_state(current)
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"请先连接设备: {e}") from e

    cfg = AIConfig(
        base_url=req.base_url.strip() or "https://api.openai.com/v1",
        api_key=req.api_key.strip(),
        model=req.model.strip() or "gpt-4o-mini",
        user_prompt=req.user_prompt,
        keep_dock=req.keep_dock,
        page1_max_apps=req.page1_max_apps,
        keep_widgets=req.keep_widgets,
    )
    save_ai_config(cfg)

    try:
        organized, meta = await asyncio.to_thread(
            build_ai_organized_layout,
            current,
            cfg,
            user_prompt=req.user_prompt.strip() or DEFAULT_USER_PROMPT,
            keep_dock=req.keep_dock,
            page1_max_apps=req.page1_max_apps,
            keep_widgets=req.keep_widgets,
            use_itunes_lookup=req.use_itunes_lookup,
            use_saved_rules=req.use_saved_rules,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI 整理失败: {e}") from e

    _session_cache["preview_state"] = organized
    validation = validate_layout_plan(current, organized).to_dict()
    return {"summary": summarize_layout(organized), "meta": meta, "validation": validation}


@app.post("/api/preview")
async def api_preview(req: OrganizeRequest) -> dict[str, Any]:
    current = _session_cache.get("current_state")
    if current is None:
        try:
            current = await get_icon_state()
            _set_current_state(current)
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"请先连接设备: {e}") from e

    organized = await asyncio.to_thread(
        build_organized_layout,
        current,
        keep_dock=req.keep_dock,
        page1_max_apps=req.page1_max_apps,
        keep_widgets=req.keep_widgets,
        use_itunes_lookup=req.use_itunes_lookup,
        use_saved_rules=req.use_saved_rules,
    )
    _session_cache["preview_state"] = organized
    validation = validate_layout_plan(current, organized).to_dict()
    return {"summary": summarize_layout(organized), "validation": validation}


@app.post("/api/preview/update")
async def api_preview_update(req: UpdatePreviewRequest) -> dict[str, Any]:
    current = _session_cache.get("current_state")
    if current is None:
        raise HTTPException(status_code=400, detail="尚未读取设备布局")
    rebuilt = _rebuild_plist_from_summary(current, req.summary)
    _session_cache["preview_state"] = rebuilt
    validation = validate_layout_plan(current, rebuilt).to_dict()
    return {"summary": summarize_layout(rebuilt), "validation": validation}


@app.post("/api/export")
async def api_export(req: ExportRequest) -> dict[str, Any]:
    if req.source == "preview":
        state = _session_cache.get("preview_state")
        if state is None:
            raise HTTPException(status_code=400, detail="请先生成整理预览再导出")
    else:
        state = await _require_current_state()

    now = datetime.datetime.now()
    filename = f"homecoming_layout_{req.source}_{now.strftime('%Y%m%d_%H%M%S')}.json"
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = EXPORT_DIR / filename
    payload = {
        "app": "Homecoming",
        "version": 1,
        "source": req.source,
        "exportedAt": now.isoformat(timespec="seconds"),
        "summary": summarize_layout(state),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "filename": filename, "path": str(path.resolve())}


@app.get("/api/diff")
async def api_diff() -> dict[str, Any]:
    current = _session_cache.get("current_state")
    preview = _session_cache.get("preview_state")
    if current is None or preview is None:
        raise HTTPException(status_code=400, detail="请先生成或编辑整理预览")
    return compute_layout_diff(current, preview)


@app.post("/api/apply")
async def api_apply() -> dict[str, Any]:
    preview = _session_cache.get("preview_state")
    if preview is None:
        raise HTTPException(status_code=400, detail="请先生成整理预览")
    try:
        res = await apply_icon_state(
            preview,
            backup_dir=DEFAULT_BACKUP_DIR,
            auto_backup=True,
            verify_readback=True,
        )
        _set_current_state(await get_icon_state())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"应用布局失败: {e}") from e

    return {
        "ok": True,
        "backupFilename": res.get("backupFilename"),
        "verified": res.get("verified", False),
        "adjusted": res.get("adjusted", False),
        "backups": list_backups(DEFAULT_BACKUP_DIR),
        "hasUndoWrite": get_latest_pre_apply_backup(DEFAULT_BACKUP_DIR) is not None,
        "summary": summarize_layout(_session_cache["current_state"]),
    }


@app.post("/api/undo-last-write")
async def api_undo_last_write() -> dict[str, Any]:
    latest = get_latest_pre_apply_backup(DEFAULT_BACKUP_DIR)
    if latest is None:
        raise HTTPException(status_code=404, detail="暂无可撤销的写入记录")
    try:
        await restore_icon_state(latest)
        _set_current_state(await get_icon_state())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"撤销写入失败: {e}") from e
    return {
        "ok": True,
        "restoredFrom": latest.name,
        "summary": summarize_layout(_session_cache["current_state"]),
    }


@app.post("/api/restore")
async def api_restore(req: RestoreRequest) -> dict[str, Any]:
    target = (DEFAULT_BACKUP_DIR / req.filename).resolve()
    if not target.exists() or target.parent != DEFAULT_BACKUP_DIR.resolve():
        raise HTTPException(status_code=404, detail="找不到指定的备份文件")
    try:
        validate_backup_state(load_plist_state(target))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"备份文件无效: {e}") from e
    try:
        # Keep a safety copy of the current layout so a restore can itself be undone
        await backup_icon_state(backup_dir=DEFAULT_BACKUP_DIR, label="pre_restore")
        await restore_icon_state(target)
        _set_current_state(await get_icon_state())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"恢复备份失败: {e}") from e

    return {
        "ok": True,
        "summary": summarize_layout(_session_cache["current_state"]),
        "backups": list_backups(DEFAULT_BACKUP_DIR),
    }


@app.post("/api/rules/save")
async def api_save_rules(req: SaveRulesRequest) -> dict[str, Any]:
    state = (
        _session_cache.get("preview_state")
        if req.source == "preview" and _session_cache.get("preview_state") is not None
        else _session_cache.get("current_state")
    )
    if state is None:
        raise HTTPException(status_code=400, detail="暂无可保存的布局")
    save_user_rules(state)
    return {"ok": True, "rules": get_rules_summary()}


@app.get("/api/icon/{bundle_id:path}")
async def api_icon(bundle_id: str) -> Response:
    if not bundle_id:
        raise HTTPException(status_code=404, detail="Empty bundle id")
    try:
        png = await get_icon_png(bundle_id)
    except Exception as exc:
        logger.debug("读取图标失败 %s: %s", bundle_id, exc)
        png = None
    if not png:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 60 60">'
            '<rect width="60" height="60" rx="14" fill="#3a3f4b"/>'
            '<text x="30" y="37" text-anchor="middle" fill="#cbd5e1" '
            'font-family="-apple-system,sans-serif" font-size="22" font-weight="600">A</text>'
            "</svg>"
        )
        return Response(content=svg, media_type="image/svg+xml")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


def _run_server(host: str, port: int) -> None:
    uvicorn.run(app, host=host, port=port, log_level="warning")


def _wait_for_server(host: str, port: int, timeout: float = 10.0) -> None:
    """Block until the local FastAPI server accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"本地服务启动超时: http://{host}:{port}")


def launch_gui(host: str = "127.0.0.1", port: int = 18765, use_browser: bool = False) -> None:
    """Start the local FastAPI backend and open the desktop window (or browser)."""
    server_thread = threading.Thread(target=_run_server, args=(host, port), daemon=True)
    server_thread.start()
    url = f"http://{host}:{port}"
    _wait_for_server(host, port)

    if use_browser:
        import webbrowser

        webbrowser.open(url)
        print(f"Homecoming running at {url} (Ctrl+C to stop)")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return

    import webview

    def _set_macos_dock_icon() -> None:
        try:
            from AppKit import NSApplication, NSImage

            logo_path = STATIC_DIR / "app_icon.png"
            if not logo_path.exists():
                logo_path = STATIC_DIR / "logo.png"
            if logo_path.exists():
                ns_img = NSImage.alloc().initWithContentsOfFile_(str(logo_path))
                if ns_img:
                    NSApplication.sharedApplication().setApplicationIconImage_(ns_img)
        except Exception as exc:
            logger.debug("设置 macOS Dock 图标失败: %s", exc)

    webview.create_window(
        "Homecoming",
        url,
        width=1280,
        height=820,
        min_size=(1020, 680),
    )
    webview.start(_set_macos_dock_icon)
