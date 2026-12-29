# Homecoming

Open-source iOS Home Screen organizer over USB — back up your current layout, auto-categorize 200+ apps into clean pages & folders, preview visually, and apply without jailbreak or MDM lock-in.

## Features

- **Zero lock-in**: Uses iOS `com.apple.springboardservices` over USB. Once applied, unplug and drag icons freely as usual.
- **Safety first**: Automatically backs up your existing Home Screen layout before any write, with one-click restore.
- **Smart organization**: Categorizes installed apps into clean pages and folders.
- **Local & private**: Everything runs locally on your Mac. No device data is uploaded or committed.

## Prerequisites

- macOS with Python 3.11+ (or Conda)
- iPhone connected via USB cable ("Trust This Computer" enabled)

## Quick Start

```bash
conda create -n homecoming python=3.12 -y
conda activate homecoming
pip install -e .
```

## License

MIT
