<p align="center">
  <img src="assets/logo.png" width="96" alt="Homecoming Logo" />
</p>

<h1 align="center">Homecoming</h1>

<p align="center">
  <strong>English</strong> · <a href="README_ZH.md">简体中文</a>
</p>

Open-source iOS Home Screen organizer over USB — back up your current layout losslessly, auto-categorize 200+ apps into clean pages & folders with any OpenAI-compatible model, preview in a lightweight desktop window, fine-tune by drag and drop, and apply without jailbreak or MDM lock-in.

## ✨ Features

- 🤖 **AI-powered organization with zero-loss guard**: Works with any OpenAI-compatible API (DeepSeek, OpenAI, Gemini, local Ollama, custom gateways) and strictly validates that no app is dropped, duplicated or hallucinated. Save any hand-tuned layout as personal rules and reuse them next time.
- 🗂 **Visual drag-and-drop editor & diff review**: Rearrange apps across pages, merge or rename folders in the simulated iPhone canvas (⌘Z to undo), and review a per-app change list plus safety validation before writing.
- 🛟 **Lossless backup, read-only preview & one-click restore**: Automatically saves a native binary `.plist` backup before any write. Preview any historical backup without touching the phone, restore with an extra safety backup taken first, or undo the last write from the header.
- 📤 **Layout export**: Export the current Home Screen or the generated preview as a JSON file into `exports/` for archiving or sharing.
- 🔓 **Zero lock-in**: Uses iOS `com.apple.springboardservices` over USB/Wi-Fi. After applying, unplug your iPhone and drag/edit icons freely as usual.
- 🪶 **Lightweight desktop GUI**: Native macOS `WKWebView` window via `pywebview` (no bloated Electron bundle), displaying real app icons fetched from your iPhone.
- 🔒 **Local & private**: Runs 100% locally. Personal layouts, backups, exports and icon caches live in gitignored local folders.

## Requirements

- macOS, Python 3.11+ (Conda recommended)
- An iPhone connected via USB (or paired over Wi-Fi) and trusted on this computer

## Quick Start

```bash
git clone https://github.com/ethanmakes/Homecoming.git
cd Homecoming
conda create -n homecoming python=3.12 -y
conda activate homecoming
pip install -e .

# Launch desktop GUI
homecoming
```

Typical workflow in the app:

1. Connect and unlock your iPhone, tap "Trust", and confirm the device pill in the top-right shows connected.
2. Fill in `API Base URL`, `API Key` and model name on the right (saved locally for next launch), adjust your preferences, then click **AI 生成预览** (AI preview) or **本地规则预览** (local rules preview) to see the result on the simulated iPhone.
3. In the preview editor, drag apps across pages, drop onto a folder to merge, or click a folder to rename it or move apps out (⌘Z to undo).
4. Click **核对变更并写入 iPhone** to review the per-app diff and validation result, then confirm with **确认写入 iPhone**.
5. To roll back, use **撤销上次写入** in the header, or click **预览** (preview, read-only) / **恢复** (restore, with an automatic safety backup of the current layout) in the backup list.
6. Use **导出 JSON** in the toolbar to export the current or preview layout to `exports/`.

### CLI Commands

```bash
homecoming devices              # List connected iOS devices
homecoming backup               # Save a lossless .plist backup
homecoming organize             # Dry-run preview of organized layout
homecoming organize --apply     # Auto-backup and apply layout to iPhone
homecoming restore <file.plist> # Restore a previous backup
```

## Development

```bash
pip install -e ".[dev]"
pytest
```

Unit tests cover layout validation, rule-based categorization, AI response parsing and zero-loss fallback logic, and run without a connected device.

## Notes

- Applying a new layout does not keep Home Screen widgets by default (apps and their data are untouched; re-add widgets afterwards as needed).
- Only icon arrangement is modified — no apps are uninstalled and no app data is changed.
- Local data folders (all gitignored): `backups/` holds lossless `.plist` backups and JSON previews, `data/` holds AI config, iTunes genre cache and icon cache, `exports/` holds exported layout JSON. Paths are resolved relative to the working directory, so run `homecoming` from the project root.
- Only services exposed by iOS are used; protected data such as Screen Time usage statistics cannot be read.

## License

MIT
