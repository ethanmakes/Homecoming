"""CLI entrypoint for Homecoming (launches desktop GUI by default)."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from homecoming.device import (
    DEFAULT_BACKUP_DIR,
    apply_icon_state,
    backup_icon_state,
    get_icon_state,
    list_devices,
    restore_icon_state,
    run_sync,
)
from homecoming.organizer import build_organized_layout, summarize_layout
from homecoming.web import launch_gui


def main() -> None:
    logging.basicConfig(
        level=os.getenv("HOMECOMING_LOG_LEVEL", "WARNING").upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(
        prog="homecoming",
        description="Open-source iOS Home Screen organizer over USB.",
    )
    sub = parser.add_subparsers(dest="command")

    gui_cmd = sub.add_parser("gui", help="Launch desktop GUI window (default)")
    gui_cmd.add_argument("--browser", action="store_true", help="Open in default web browser instead of native window")
    gui_cmd.add_argument("--port", type=int, default=18765, help="Local server port")

    sub.add_parser("devices", help="List connected iOS devices")
    sub.add_parser("backup", help="Save a lossless backup of the current Home Screen layout")

    restore_cmd = sub.add_parser("restore", help="Restore a lossless .plist backup to the device")
    restore_cmd.add_argument("plist_path", type=Path, help="Path to the backup .plist file")

    org_cmd = sub.add_parser("organize", help="Auto-organize Home Screen from CLI")
    org_cmd.add_argument("--apply", action="store_true", help="Apply layout to device (omit for dry-run preview)")

    args = parser.parse_args()

    if args.command in (None, "gui"):
        launch_gui(
            port=getattr(args, "port", 18765),
            use_browser=getattr(args, "browser", False),
        )
    elif args.command == "devices":
        for d in run_sync(list_devices()):
            print(f"{d.name} ({d.product_type}, iOS {d.ios_version}) [{d.connection_type}] {d.udid}")
    elif args.command == "backup":
        path = run_sync(backup_icon_state(DEFAULT_BACKUP_DIR))
        print(f"Saved lossless backup: {path}")
    elif args.command == "restore":
        run_sync(restore_icon_state(args.plist_path))
        print(f"Restored layout from {args.plist_path}")
    elif args.command == "organize":
        state = run_sync(get_icon_state())
        organized = build_organized_layout(state)
        summary = summarize_layout(organized)
        print(f"Preview: {summary['totalApps']} apps -> {summary['totalPages']} pages, {summary['totalFolders']} folders")
        if args.apply:
            res = run_sync(apply_icon_state(organized, backup_dir=DEFAULT_BACKUP_DIR))
            print(f"Auto-backup saved: {res['backupFilename']}")
            print(f"Applied and read-back verified: {res['verified']} (adjusted={res['adjusted']})")
        else:
            print("Dry-run complete. Re-run with --apply to write to your iPhone.")


if __name__ == "__main__":
    main()
