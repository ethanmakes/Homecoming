"""iOS device communication over usbmux (USB and Wi-Fi) via pymobiledevice3."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import plistlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pymobiledevice3 import usbmux
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.installation_proxy import InstallationProxyService
from pymobiledevice3.services.springboard import SpringBoardServicesService


logger = logging.getLogger(__name__)

DEFAULT_BACKUP_DIR = Path("backups")
DEFAULT_ICON_CACHE_DIR = Path("data/icon_cache")
READBACK_POLL_INTERVAL_SECONDS = 0.5
READBACK_TIMEOUT_SECONDS = 6.0


@dataclass
class DeviceInfo:
    udid: str
    name: str
    product_type: str
    ios_version: str
    connection_type: str


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime.datetime):
        return obj.isoformat()
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="replace")
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def is_folder(item: Any) -> bool:
    """Return True if an icon state entry represents a real Home Screen folder."""
    return (
        isinstance(item, dict)
        and "iconLists" in item
        and item.get("listType") == "folder"
    )


def is_widget(item: Any) -> bool:
    """Return True if an icon state entry represents a widget or widget stack."""
    return isinstance(item, dict) and (
        "widgetIdentifier" in item or item.get("iconType") in ("widget", "custom")
    )


def is_app_icon(item: Any) -> bool:
    """Return True if an icon state entry represents a regular app icon."""
    return (
        isinstance(item, dict)
        and ("bundleIdentifier" in item or "displayIdentifier" in item)
        and not is_folder(item)
        and not is_widget(item)
    )


async def list_devices() -> list[DeviceInfo]:
    """List connected iOS devices visible to usbmuxd (USB preferred over Network)."""
    raw_devices = await usbmux.list_devices()
    seen: dict[str, DeviceInfo] = {}
    for dev in raw_devices:
        # Prefer USB over Network if the same UDID appears on both
        if dev.serial in seen and not dev.is_usb:
            continue
        try:
            lockdown = await create_using_usbmux(
                serial=dev.serial,
                connection_type="USB" if dev.is_usb else "Network",
            )
            info = DeviceInfo(
                udid=dev.serial,
                name=lockdown.display_name or dev.serial,
                product_type=lockdown.product_type or "iPhone",
                ios_version=lockdown.product_version or "unknown",
                connection_type="USB" if dev.is_usb else "Wi-Fi",
            )
            seen[dev.serial] = info
        except Exception as exc:
            logger.debug("跳过无法读取的设备 %s: %s", dev.serial, exc)
            continue
    return list(seen.values())


async def _connect_lockdown(udid: str | None = None):
    return await create_using_usbmux(serial=udid)


async def get_icon_state(udid: str | None = None) -> list[Any]:
    """Fetch the raw SpringBoard icon state from the connected device."""
    lockdown = await _connect_lockdown(udid)
    async with SpringBoardServicesService(lockdown=lockdown) as sb:
        return await sb.get_icon_state(format_version="2")


async def backup_icon_state(
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    udid: str | None = None,
    label: str = "backup",
    state: list[Any] | None = None,
) -> Path:
    """Save a lossless binary plist backup (plus JSON preview) of the current Home Screen layout.

    Pass ``state`` when the caller already fetched the layout to avoid a redundant device read.
    """
    backup_dir.mkdir(parents=True, exist_ok=True)
    if state is None:
        state = await get_icon_state(udid=udid)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    plist_path = backup_dir / f"icon_state_{label}_{timestamp}.plist"
    json_path = backup_dir / f"icon_state_{label}_{timestamp}.json"

    with plist_path.open("wb") as f:
        plistlib.dump(state, f, fmt=plistlib.FMT_BINARY)
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2, default=_json_default)

    return plist_path


def list_backups(backup_dir: Path = DEFAULT_BACKUP_DIR) -> list[dict[str, Any]]:
    """Return available lossless .plist backups sorted newest-first."""
    if not backup_dir.exists():
        return []
    files = sorted(backup_dir.glob("*.plist"), key=lambda p: p.stat().st_mtime, reverse=True)
    result = []
    for p in files:
        stat = p.stat()
        result.append(
            {
                "filename": p.name,
                "path": str(p),
                "size": stat.st_size,
                "modified": datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(
                    timespec="seconds"
                ),
            }
        )
    return result


def load_plist_state(plist_path: Path) -> list[Any]:
    """Load an icon state from a lossless plist backup file."""
    with plist_path.open("rb") as f:
        return plistlib.load(f)


def validate_backup_state(state: Any) -> None:
    """Raise ValueError if a loaded plist does not look like a SpringBoard icon state."""
    if not isinstance(state, list) or not state:
        raise ValueError("备份文件不是有效的桌面布局（顶层应为非空数组）")
    if not isinstance(state[0], list):
        raise ValueError("备份文件缺少 Dock 栏数据")
    for idx, page in enumerate(state):
        if not isinstance(page, list):
            raise ValueError(f"备份文件第 {idx} 页格式异常")
        for item in page:
            if not isinstance(item, dict):
                raise ValueError(f"备份文件第 {idx} 页包含非法条目")
            if is_folder(item):
                for sub in item.get("iconLists", []):
                    if not isinstance(sub, list):
                        raise ValueError(f"备份文件第 {idx} 页的文件夹结构异常")


async def restore_icon_state(plist_path: Path, udid: str | None = None) -> None:
    """Restore a previously backed-up lossless .plist icon state to the device."""
    state = load_plist_state(plist_path)
    validate_backup_state(state)
    lockdown = await _connect_lockdown(udid)
    async with SpringBoardServicesService(lockdown=lockdown) as sb:
        await sb.set_icon_state(state)


def get_latest_pre_apply_backup(backup_dir: Path = DEFAULT_BACKUP_DIR) -> Path | None:
    """Return the most recent pre_apply .plist backup for one-click undo."""
    if not backup_dir.exists():
        return None
    files = sorted(
        backup_dir.glob("icon_state_pre_apply_*.plist"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


def _extract_bundle_ids(state: list[Any]) -> set[str]:
    ids: set[str] = set()
    for page in state:
        if not isinstance(page, list):
            continue
        for item in page:
            if is_folder(item):
                for sub in item.get("iconLists", []):
                    for a in sub:
                        if is_app_icon(a):
                            aid = a.get("bundleIdentifier") or a.get("displayIdentifier")
                            if aid:
                                ids.add(aid)
            elif is_app_icon(item):
                aid = item.get("bundleIdentifier") or item.get("displayIdentifier")
                if aid:
                    ids.add(aid)
    return ids


async def apply_icon_state(
    new_state: list[Any],
    udid: str | None = None,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    auto_backup: bool = True,
    verify_readback: bool = True,
) -> dict[str, Any]:
    """Apply a new icon state with pre-write backup, read-back verification, and auto-rollback."""
    from homecoming.validator import validate_layout_plan

    before_state = await get_icon_state(udid=udid)
    validation = validate_layout_plan(before_state, new_state)
    if not validation.valid:
        raise ValueError("写入前安全校验未通过: " + "; ".join(validation.errors))

    backup_path: Path | None = None
    if auto_backup:
        backup_path = await backup_icon_state(
            backup_dir=backup_dir, udid=udid, label="pre_apply", state=before_state
        )

    lockdown = await _connect_lockdown(udid)
    async with SpringBoardServicesService(lockdown=lockdown) as sb:
        await sb.set_icon_state(new_state)

    result: dict[str, Any] = {
        "backupPath": backup_path,
        "backupFilename": backup_path.name if backup_path else None,
        "verified": False,
        "adjusted": False,
        "autoRolledBack": False,
        "missingAfterWrite": [],
    }

    if verify_readback:
        expected_ids = _extract_bundle_ids(new_state)
        actual_ids: set[str] = set()
        missing: list[str] = []
        deadline = time.monotonic() + READBACK_TIMEOUT_SECONDS
        while True:
            await asyncio.sleep(READBACK_POLL_INTERVAL_SECONDS)
            after_state = await get_icon_state(udid=udid)
            actual_ids = _extract_bundle_ids(after_state)
            missing = sorted(expected_ids - actual_ids)
            if not missing or time.monotonic() >= deadline:
                break
        result["missingAfterWrite"] = missing

        if missing:
            # Never report success when apps disappeared after the SpringBoard write
            if backup_path is not None:
                # Auto-rollback if any expected app went missing after SpringBoard write
                await restore_icon_state(backup_path, udid=udid)
                result["autoRolledBack"] = True
                raise RuntimeError(
                    f"写后回读发现 {len(missing)} 个 App 丢失，已自动回滚到写入前备份 ({backup_path.name})"
                )
            raise RuntimeError(
                f"写后回读发现 {len(missing)} 个 App 丢失，且未生成写入前备份，请手动恢复桌面"
            )

        result["verified"] = True
        result["adjusted"] = len(actual_ids) != len(expected_ids)

    return result


async def get_installed_apps(udid: str | None = None) -> dict[str, dict[str, Any]]:
    """Fetch installed user and system apps metadata via InstallationProxy."""
    lockdown = await _connect_lockdown(udid)
    async with InstallationProxyService(lockdown=lockdown) as proxy:
        apps = await proxy.get_apps(application_type="Any")
    simplified: dict[str, dict[str, Any]] = {}
    for bundle_id, meta in apps.items():
        name = (
            meta.get("CFBundleDisplayName")
            or meta.get("CFBundleName")
            or bundle_id
        )
        simplified[bundle_id] = {
            "bundleIdentifier": bundle_id,
            "displayName": name,
            "applicationType": meta.get("ApplicationType", "Unknown"),
            "version": meta.get("CFBundleShortVersionString", ""),
        }
    return simplified


# Icon reads are the hottest path (200+ requests per page render), so keep one
# SpringBoard service open per device instead of re-handshaking usbmux per icon.
_icon_service_lock = asyncio.Lock()
_icon_call_lock = asyncio.Lock()
_icon_services: dict[str, SpringBoardServicesService] = {}


async def _get_icon_service(udid: str | None) -> SpringBoardServicesService:
    key = udid or ""
    async with _icon_service_lock:
        svc = _icon_services.get(key)
        if svc is None:
            lockdown = await _connect_lockdown(udid)
            svc = SpringBoardServicesService(lockdown=lockdown)
            await svc.__aenter__()
            _icon_services[key] = svc
        return svc


async def _reset_icon_service(udid: str | None) -> None:
    key = udid or ""
    async with _icon_service_lock:
        svc = _icon_services.pop(key, None)
    if svc is not None:
        try:
            await svc.__aexit__(None, None, None)
        except Exception:
            pass


async def get_icon_png(
    bundle_id: str,
    udid: str | None = None,
    cache_dir: Path = DEFAULT_ICON_CACHE_DIR,
) -> bytes | None:
    """Fetch an app's PNG icon bytes with local disk caching."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    safe_name = bundle_id.replace("/", "_") + ".png"
    cache_file = cache_dir / safe_name
    if cache_file.exists():
        return cache_file.read_bytes()

    async with _icon_call_lock:
        try:
            svc = await _get_icon_service(udid)
            png_bytes = await svc.get_icon_pngdata(bundle_id)
        except Exception:
            # Stale channel (e.g. device reconnected): reconnect once
            await _reset_icon_service(udid)
            svc = await _get_icon_service(udid)
            png_bytes = await svc.get_icon_pngdata(bundle_id)
    if png_bytes:
        cache_file.write_bytes(png_bytes)
    return png_bytes


def run_sync(coro):
    """Run an async device coroutine from synchronous code."""
    return asyncio.run(coro)
