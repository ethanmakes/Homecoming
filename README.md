<p align="center">
  <img src="assets/logo.png" width="96" alt="Homecoming Logo" />
</p>

<h1 align="center">Homecoming</h1>

<p align="center">
  <strong>English</strong> · <a href="README_ZH.md">简体中文</a>
</p>

Open-source iOS Home Screen organizer over USB — back up your current layout losslessly, auto-categorize 200+ apps into clean pages & folders, preview in a lightweight desktop window, and apply without jailbreak or MDM lock-in.

## ✨ Features

- 🤖 **AI-powered organization**: Works with any OpenAI-compatible API (DeepSeek, OpenAI, Gemini, local Ollama, etc.) with a strict zero-app-loss safety guard.
- 🔓 **Zero lock-in**: Uses iOS `com.apple.springboardservices` over USB/Wi-Fi. After applying, unplug your iPhone and drag/edit icons freely as usual.
- 🛟 **Lossless backup & one-click restore**: Automatically saves a native binary `.plist` backup before any write.
- 🪶 **Lightweight desktop GUI**: Native macOS `WKWebView` window via `pywebview` (no bloated Electron bundle), displaying real app icons fetched from your iPhone.
- 🔒 **Local & private**: Runs 100% locally. Personal layouts, backups, and icon caches are ignored by `.gitignore`.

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

## License

MIT
