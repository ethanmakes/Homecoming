<p align="center">
  <img src="assets/logo.png" width="96" alt="Homecoming Logo" />
</p>

<h1 align="center">Homecoming</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

开源的 iOS 桌面一键整理工具 —— 通过 USB / Wi-Fi 连接你的 iPhone，无损备份当前主屏幕布局，结合任意 OpenAI 兼容大模型将 200+ App 智能分类为整洁的页面与文件夹，支持桌面可视化预览、拖拽微调、一键写入与一键恢复。

## ✨ 特性

- 🤖 **AI 智能分类 + 零丢失保护**：支持任意 OpenAI 兼容接口（DeepSeek、OpenAI、Gemini、本地 Ollama 及自定义中转 API），内置严格防遗漏校验，绝不会弄丢或编造任何 App 图标；满意的手工布局可「记住为我的规则」，下次整理优先复用。
- 🗂 **可视化拖拽编辑与变更核对**：预览生成后可在多页画布中跨页拖拽 App、合并或重命名文件夹（支持 ⌘Z 撤销）；写入前逐项展示变更清单与安全校验结果。
- 🛟 **无损备份、只读预览与一键恢复**：每次写入前自动保存原生二进制 `.plist` 备份；备份列表可只读预览任意历史布局；恢复前会自动再为当前桌面存一份安全备份；顶部「撤销上次写入」可一键回滚。
- 📤 **布局方案导出**：可将当前桌面或预览方案导出为 JSON 文件（保存在 `exports/`），便于留档或分享。
- 🔓 **无越狱、无 MDM 锁死**：基于 iOS `com.apple.springboardservices` 服务，写入完成后拔掉数据线，所有图标与文件夹仍可随时自由拖动、重命名与删改，无任何后遗症。
- 🪶 **轻量原生桌面窗口**：通过 `pywebview` 复用 macOS 系统自带 `WKWebView`（无臃肿 Electron 内核），内置模拟 iPhone 主屏幕网格并拉取真机 App 图标实时预览。
- 🔒 **本地运行、隐私安全**：全程 100% 本地运行，个人备份、API 配置、导出文件与图标缓存均保存在被 `.gitignore` 忽略的本地目录中。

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

启动后的使用流程：

1. 连接 iPhone 并解锁、点「信任」，确认右上角设备状态显示已连接；
2. 在右侧填入 `API Base URL`、`API Key` 与模型名称（自动保存在本地，下次打开无需重填），按需编辑整理偏好，点击 **「AI 生成预览」**（或 **「本地规则预览」**）在左侧模拟 iPhone 中查看分类效果；
3. 在「整理编辑预览」中可直接拖拽 App 跨页、拖到文件夹上合并、点击文件夹改名或移出 App（⌘Z 撤销）；
4. 点击 **「核对变更并写入 iPhone」**，确认逐项变更清单与安全校验通过后，再点 **「确认写入 iPhone」** 写入手机；
5. 如需回退：备份列表中点击 **「预览」** 只读查看历史布局，点击 **「恢复」** 还原（恢复前会自动备份当前桌面）；顶部 **「撤销上次写入」** 可一键回滚最近一次写入；
6. 工具栏 **「导出 JSON」** 可将当前桌面或预览方案导出到 `exports/`。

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
- 本地数据目录（均已被 `.gitignore` 忽略）：`backups/` 存放无损 `.plist` 备份及 JSON 预览，`data/` 存放 AI 配置、iTunes 分类缓存与图标缓存，`exports/` 存放导出的布局 JSON。这些目录相对启动时的工作目录解析，建议在项目根目录执行 `homecoming`。
- 仅支持通过系统公开服务读取/写入桌面布局，无法获取屏幕使用时间等受系统保护的数据。

## 开源协议

[MIT](LICENSE)
