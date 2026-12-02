# Changelog

All notable changes to WhisprRT are documented in this file.

## [0.5.0] - 2026-12-02

### Added
- **AI 会议纪要 SSE 实时流式输出与中断**：新增 `POST /summary/stream` 接口，逐 token 流式呈现纪要内容，支持中途点击「停止」取消，完成后自动落盘至 SQLite `sessions.summary`。
- **本地 AI 模型自动探测**：新增 `GET /summary/models`（兼容 OpenAI `/v1/models` 与 Ollama `/api/tags`），在「本地 AI 接口配置」中一键探测并点选本机已安装模型。
- **正文内实时检索与安全高亮跳转**：新增折叠式正文查找条（`Ctrl/⌘ + K`），严格基于安全 DOM 高亮全部匹配词并支持 `Enter` / `Shift+Enter` 快速定位。
- **深色 / 浅色双主题模式**：顶部栏一键切换护眼深色模式，支持自动跟随系统主题并无闪烁持久化。
- **全局键盘快捷键**：支持 `Space` / `Alt+R`（开始或暂停录音）、`Alt+M`（麦克风静音）、`Alt+S`（电脑音频静音）、`Alt+A`（AI 纪要）、`Alt+H`（历史记录）、`Ctrl/⌘+K`（正文查找）。
- **CLI 离线文件转写子命令与健康检查**：新增 `whisprrt transcribe <文件> [-f txt|md|srt|json] [-o 输出路径]`、`whisprrt --version` 以及 `GET /health` 探活端点。
- **开源社区模板**：新增 `.github/ISSUE_TEMPLATE/` 与 `.github/PULL_REQUEST_TEMPLATE.md`。

## [0.4.0] - 2026-12-02

### Added
- **本地用户配置持久化** (`app/services/settings.py`)：自动记住上次选择的模型、语言、专业词表与本地 AI 接口配置，存储于 `~/.whisprrt/settings.json`（POSIX 权限 `0600`，API Key 默认脱敏不回传）。
- **专业热词 / 人名词典**：在右侧「识别偏好」新增热词输入，自动规整去重并通过 Whisper `initial_prompt` 注入实时与离线文件转写。
- **本地 AI 会议纪要** (`app/services/summary.py` & `app/api/endpoints/summary.py`)：零额外依赖对接本机 Ollama、LM Studio 或 OpenAI 兼容接口，内置「会议纪要 / 要点速览 / 口语润色」三种模板，自动存入 SQLite `sessions.summary` 并支持复制与导出 Markdown。
- **本地模型缓存可视化管理**：新增 `GET /models/cache` 与 `DELETE /models/cache/{model_name}` 接口及前端可折叠缓存面板，展示各模型磁盘占用并安全清理闲置模型。
- **录音中音频源实时热静音**：支持在录音中途单独开启或静音麦克风与电脑音频，无需停止当前会话。
- **开源社区文档**：补齐 `README_EN.md`、`CONTRIBUTING.md` 与 `CHANGELOG.md`。

### Improved
- **多语种幻觉抑制**：扩展 `app/services/streaming.py` 过滤英文常见片尾字幕幻觉（如 `Thank you for watching`、`Please subscribe to my channel` 等）与英文单词异常连续重复。
- **SQLite 平滑迁移**：老版本数据库启动时自动补齐 `sessions.summary` 列，保持历史数据完全兼容。
- **自动化测试覆盖**：总测试数扩充至 84 项 Python 单元测试 + 20 项前端单元测试。

## [0.3.0]

### Added
- 本地 SQLite 历史会话库（`~/.whisprrt/whisprrt.db`），支持全文搜索、重命名、历史回放与点击段落在线校对。
- 录音中途「暂停 / 继续」功能。
- 双音源（麦克风 + 电脑音频）基于通道能量的 `[我]` / `[对方]` 自动说话人标注。
- 零额外依赖离线音视频文件拖入与点击导入转写（支持 MP3/WAV/M4A/MP4/FLAC/OGG/WebM 等）。
- 统一品牌视觉体系（自定义 SVG Favicon、自定义下拉组件、使用指南弹窗与无原生弹窗的模态对话框）。

## [0.2.0]

### Added
- `lifespan` 异步后台预热模型与完整模型状态机（`idle` / `loading` / `ready` / `error`），网页即时打开不阻塞。
- `whisprrt` CLI 入口（支持 `--host`、`--port`、`--model`、`--hf-mirror`、`--open`）。
- 内存多格式导出（TXT / Markdown / SRT 字幕 / JSON）、实时音频电平条、设备热刷新、非 16kHz 硬件自动重采样。
- MIT License 与 GitHub Actions CI 工作流。

### Security & Stability
- 默认监听 `127.0.0.1:8000` 防局域网未授权访问；所有状态变更端点强制 `POST`；前端彻底消除 `innerHTML` XSS 风险。
- 移除冗余 Bootstrap 静态资源，全部图标改为轻量内联 SVG。

## [0.1.0]

### Added
- 初始版本：基于 Whisper（Apple Silicon MLX / faster-whisper）的本地实时语音转写 Web 工具。
