"""Local FastAPI backend and pywebview desktop shell for Homecoming."""

from __future__ import annotations

import asyncio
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
    list_backups,
    list_devices,
    restore_icon_state,
)
from homecoming.organizer import build_organized_layout, summarize_layout

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Homecoming")

# In-memory cache of the latest fetched raw state & previewed organized state
_session_cache: dict[str, Any] = {
    "current_state": None,
    "preview_state": None,
}


class OrganizeRequest(BaseModel):
    keep_dock: bool = True
    page1_max_apps: int = 0
    keep_widgets: bool = False


class AIOrganizeRequest(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    user_prompt: str = DEFAULT_USER_PROMPT
    keep_dock: bool = True
    page1_max_apps: int = 0
    keep_widgets: bool = False


class RestoreRequest(BaseModel):
    filename: str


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
    _session_cache["current_state"] = state
    return {"summary": summarize_layout(state)}


@app.get("/api/backups")
async def api_backups() -> dict[str, Any]:
    return {"backups": list_backups(DEFAULT_BACKUP_DIR)}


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
            _session_cache["current_state"] = current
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
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI 整理失败: {e}") from e

    _session_cache["preview_state"] = organized
    return {"summary": summarize_layout(organized), "meta": meta}


@app.post("/api/preview")
async def api_preview(req: OrganizeRequest) -> dict[str, Any]:
    current = _session_cache.get("current_state")
    if current is None:
        try:
            current = await get_icon_state()
            _session_cache["current_state"] = current
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"请先连接设备: {e}") from e

    organized = build_organized_layout(
        current,
        keep_dock=req.keep_dock,
        page1_max_apps=req.page1_max_apps,
        keep_widgets=req.keep_widgets,
    )
    _session_cache["preview_state"] = organized
    return {"summary": summarize_layout(organized)}


@app.post("/api/apply")
async def api_apply() -> dict[str, Any]:
    preview = _session_cache.get("preview_state")
    if preview is None:
        raise HTTPException(status_code=400, detail="请先生成整理预览")
    try:
        backup_path = await apply_icon_state(
            preview,
            backup_dir=DEFAULT_BACKUP_DIR,
            auto_backup=True,
        )
        _session_cache["current_state"] = preview
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"应用布局失败: {e}") from e

    return {
        "ok": True,
        "backupFilename": backup_path.name if backup_path else None,
        "backups": list_backups(DEFAULT_BACKUP_DIR),
    }


@app.post("/api/restore")
async def api_restore(req: RestoreRequest) -> dict[str, Any]:
    target = (DEFAULT_BACKUP_DIR / req.filename).resolve()
    if not target.exists() or target.parent != DEFAULT_BACKUP_DIR.resolve():
        raise HTTPException(status_code=404, detail="找不到指定的备份文件")
    try:
        await restore_icon_state(target)
        _session_cache["current_state"] = await get_icon_state()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"恢复备份失败: {e}") from e

    return {
        "ok": True,
        "summary": summarize_layout(_session_cache["current_state"]),
    }


@app.get("/api/icon/{bundle_id:path}")
async def api_icon(bundle_id: str) -> Response:
    if not bundle_id:
        raise HTTPException(status_code=404, detail="Empty bundle id")
    try:
        png = await get_icon_png(bundle_id)
    except Exception:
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


def launch_gui(host: str = "127.0.0.1", port: int = 18765, use_browser: bool = False) -> None:
    """Start the local FastAPI backend and open the desktop window (or browser)."""
    server_thread = threading.Thread(target=_run_server, args=(host, port), daemon=True)
    server_thread.start()
    url = f"http://{host}:{port}"

    if use_browser:
        import webbrowser

        time.sleep(0.6)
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
        except Exception:
            pass

    time.sleep(0.5)
    webview.create_window(
        "Homecoming",
        url,
        width=1180,
        height=800,
        min_size=(960, 660),
    )
    webview.start(_set_macos_dock_icon)
