<p align="center">
  <img src="assets/logo.png" width="96" alt="Homecoming Logo" />
</p>

<h1 align="center">Homecoming</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

开源的 iOS 桌面一键整理工具 —— 通过 USB / Wi-Fi 连接你的 iPhone，无损备份当前主屏幕布局，结合任意 OpenAI 兼容大模型将 200+ App 智能分类为整洁的页面与文件夹，支持桌面可视化预览、一键写入与一键恢复。

## ✨ 特性

- 🤖 **AI 智能分类 + 零丢失保护**：支持任意 OpenAI 兼容接口（DeepSeek、OpenAI、Gemini、本地 Ollama 及自定义中转 API），内置严格防遗漏校验，绝不会弄丢或编造任何 App 图标。
- 🔓 **无越狱、无 MDM 锁死**：基于 iOS `com.apple.springboardservices` 服务，写入完成后拔掉数据线，所有图标与文件夹仍可随时自由拖动、重命名与删改，无任何后遗症。
- 🛟 **无损备份与一键恢复**：每次写入前自动保存原生二进制 `.plist` 备份，随时一键还原到整理前的完整桌面。
- 🪶 **轻量原生桌面窗口**：通过 `pywebview` 复用 macOS 系统自带 `WKWebView`（无臃肿 Electron 内核），内置模拟 iPhone 主屏幕网格并拉取真机 App 图标实时预览。
- 🔒 **本地运行、隐私安全**：全程 100% 本地运行，个人备份、API 配置与图标缓存均保存在被 `.gitignore` 忽略的本地目录中。

## 环境要求

- macOS，Python 3.11+（推荐使用 Conda）
- 已通过 USB 数据线（或局域网 Wi-Fi 同步）连接并「信任此电脑」的 iPhone

## 快速开始

```bash
git clone https://github.com/ethanmakes/Homecoming.git
cd Homecoming
conda create -n homecoming python=3.12 -y
conda activate homecoming
pip install -e .

# 启动桌面图形界面
homecoming
```

启动后在界面右侧：
1. 填入你的 `API Base URL`、`API Key` 与模型名称（自动保存在本地，下次打开无需重填）；
2. 按需编辑整理偏好，点击 **「AI 生成预览」** 在左侧模拟 iPhone 中查看分类效果；
3. 满意后点击 **「应用到 iPhone（自动先备份）」** 写入手机；如需撤销，在备份列表中点击 **「恢复」** 即可。

## 命令行用法

```bash
homecoming                      # 启动桌面 GUI 窗口
homecoming gui --browser        # 在默认浏览器中打开界面
homecoming devices              # 查看已连接的 iOS 设备
homecoming backup               # 手动保存一份无损 .plist 备份
homecoming organize             # 使用本地规则试运行预览（不写入手机）
homecoming organize --apply     # 自动备份并应用本地规则布局
homecoming restore <file.plist> # 从指定备份恢复桌面布局
```

## 开发与测试

```bash
pip install -e ".[dev]"
pytest
```

单元测试覆盖布局安全校验、规则分类、AI 响应解析与零丢失兜底逻辑，不需要连接真机即可运行。

## 注意事项

- 写入新布局时，默认不会保留主屏幕小组件（App 本体及内部数据完全不受影响，整理后可自行重新添加所需小组件）。
- 所有修改仅作用于桌面图标排列，不会卸载 App 或修改任何应用数据。

## 开源协议

[MIT](LICENSE)
