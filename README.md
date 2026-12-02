# WhisprRT

简体中文 | [English](README_EN.md)

**本地实时语音转写与会议纪要工作台。** 在浏览器里实时记录麦克风和电脑播放的声音，也支持拖入本地音视频文件离线转写，适合会议、课程、访谈与日常语音笔记。

WhisprRT 使用 Whisper 模型在本机推理（Apple Silicon 自动启用 MLX Metal GPU，Windows / Linux / Intel Mac 使用 faster-whisper）。首次使用下载好权重后即可**完全离线**运行，所有记录保存在本机，并可按需对接本机 Ollama / LM Studio 或任意 OpenAI / Anthropic 兼容 AI 网关实时流式生成会议纪要。

![WhisprRT 主界面（浅色模式）](static/screenshot.jpg)

## 核心功能

- **实时转写、暂停续写与随时静音**：边听边显示文字；浅色文字为临时识别结果，确认后进入正文。录音中途支持**暂停 / 继续**（暂停时自动确认当前句），并可随时单独开启或静音**麦克风**与**电脑音频**，不中断当前会话。
- **双音源混合与自动说话人标注**：支持同时采集麦克风与电脑回环音频（BlackHole / VB-CABLE），基于双声道能量自动标注 **`[我]` / `[对方]`**；内置实时音频电平条、设备热刷新与非 16kHz 硬件自动重采样。
- **离线音视频文件转写**：点击工具栏「导入文件」或直接把 `.mp3` / `.wav` / `.m4a` / `.mp4` / `.flac` / `.ogg` / `.webm` 等文件拖进转写区即可本地离线转写，并实时展示进度条。
- **专业热词定制与偏好持久化**：可在右侧填写专业术语、产品名或人名（逗号分隔）提升识别准确度；模型、语言、热词与本地 AI 接口配置自动保存到 `~/.whisprrt/settings.json`（文件权限 `0600`，API Key 脱敏不回传）。
- **AI 会议纪要（多协议网关 · 流式输出）**：内置「会议纪要 / 要点速览 / 口语润色」三种模板，零额外依赖对接本机 **Ollama / LM Studio** 及任意 **OpenAI（`chat/completions`）或 Anthropic（`messages`）** 兼容 AI 网关；支持**一键探测模型**、**SSE 实时流式输出**与中途停止，结果自动持久化并跟随历史记录保存，支持复制或导出 Markdown。
- **本地历史库、新建录音与多格式导出**：每次录音与文件转写自动归档至本地 SQLite 数据库（`~/.whisprrt/whisprrt.db`），支持**一键新建空白录音**（不删历史）、按标题/转写正文/AI 纪要全文搜索、重命名、点击任意分段文字在线改错字，以及内存流导出 **TXT / Markdown / SRT 字幕 / JSON**。
- **正文内查找、深色模式与键盘快捷键**：支持 `Ctrl/⌘ + K` 在当前转写正文中即时检索高亮并逐条跳转；顶部栏一键切换**浅色 / 深色**护眼主题；内置一套高频键盘快捷键与「使用指南」弹窗。
- **后台预热与本地模型缓存管理**：启动服务后网页即时可用，模型在后台异步预热并实时同步状态；支持在页面直接查看各模型本机磁盘占用，一键安全清理闲置模型缓存。
- **CLI 离线批处理与健康检查**：除 Web 工作台外，支持终端命令行直接离线转写音视频并导出，同时提供 `GET /health` 探活端点。
- **多语种幻觉抑制**：结合语音活动检测（VAD）、重叠滑动窗口以及中英文常见片尾字幕幻觉和极端重复循环过滤，减少静音或噪声下的异常输出。

> 识别延迟和准确度受模型大小、硬件性能、音源质量与背景噪声影响。Whisper 并非原生逐字流式模型，临时结果可能会被后续上下文修正，重要内容建议结合原始音频核验。

## 界面预览

| 深色模式与正文查找高亮 | 本地 AI 会议纪要（流式生成） |
| --- | --- |
| ![WhisprRT 深色模式与正文查找](static/screenshot_dark.jpg) | ![WhisprRT 本地 AI 会议纪要抽屉](static/screenshot_summary.jpg) |

## 快速开始

### 环境要求

- macOS、Windows 或 Linux，Python **3.13 或更高版本**。
- 推荐使用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 管理虚拟环境与依赖。
- 可用的麦克风；如需同时录制电脑播放的声音，需配置虚拟回环音频设备（见下文）。
- Apple Silicon Mac 请使用原生 `arm64` Python，以便自动启用 MLX 与 Apple GPU。

### 安装与启动

```bash
git clone https://github.com/zhengjim/WhisprRT.git
cd WhisprRT
uv sync
uv run whisprrt --open
```

浏览器将自动打开 **http://127.0.0.1:8000**（也可以通过 `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动）。服务启动后会在后台异步加载模型，页面状态栏与右侧模型区会实时提示进度，模型就绪后即可点击「开始转写」；按 `Ctrl+C` 停止服务。

### 命令行（CLI）用法

```bash
# 查看版本号
uv run whisprrt --version

# 指定端口、启动模型、语言或国内 Hugging Face 镜像
uv run whisprrt --port 8000 --model small --language zh --hf-mirror https://hf-mirror.com --open

# 允许局域网设备访问（默认仅监听 127.0.0.1）
uv run whisprrt --host 0.0.0.0 --port 8000

# 命令行直接离线转写本地音视频文件（支持 txt / md / srt / json）
uv run whisprrt transcribe meeting.mp4 --model small --language zh -f srt -o meeting.srt

# 临时传入专业热词并直接打印到标准输出
uv run whisprrt transcribe interview.m4a --hotwords "WhisprRT,Kubernetes" -f md
```

服务运行期间可通过 `GET http://127.0.0.1:8000/health` 获取服务版本、模型加载状态、后端与推理设备信息，便于桌面启动脚本或进程监控探活。

### 提前下载模型与完全离线使用

仓库不包含模型权重。首次使用某模型时会从 Hugging Face 自动下载（如国内访问较慢可传入 `--hf-mirror https://hf-mirror.com`）。如需部署到完全离线环境，可先在联网机器预下载对应平台的权重：

**Apple Silicon Mac（MLX）：**

```bash
uv run python -c "from huggingface_hub import snapshot_download; print(snapshot_download('mlx-community/whisper-large-v3-turbo'))"
```

**Windows、Linux 和 Intel Mac（faster-whisper）：**

```bash
uv run python -c "from faster_whisper.utils import download_model; print(download_model('large-v3-turbo'))"
```

验证离线运行：

```bash
# macOS / Linux
HF_HUB_OFFLINE=1 uv run --no-sync whisprrt --open
```

```powershell
# Windows PowerShell
$env:HF_HUB_OFFLINE = "1"
uv run --no-sync whisprrt --open
Remove-Item Env:HF_HUB_OFFLINE
```

如需跨机器迁移缓存，建议预下载和离线运行前均设置相同的 `HF_HUB_CACHE` 目录，并完整复制整个缓存目录（保留符号链接或真实文件）。注意 MLX 与 faster-whisper 权重格式不同，不能互用。

## 日常使用指南

1. **配置音源**：在右侧「音频来源」选择麦克风；如需同步收录会议对方声音或视频播放声，先配置系统回环设备并在「电脑音频」中选中它。
2. **调整识别偏好**：选择模型与语言（中文 / 英文 / 自动检测），按需填写「专业词 / 人名」提升专有名词识别率；展开「本地模型缓存」可随时查看各模型占用空间并清理闲置缓存。
3. **实时转写与热静音**：点击「开始转写」开始收音；录音中可随时点击「暂停 / 继续」，或通过底部快捷按钮 / 右侧开关单独静音「麦」与「电脑」，不会中断当前会话。
4. **查找、校对与历史归档**：点击「查找」（`Ctrl/⌘ + K`）在长转写正文中快速定位关键词；录音结束后点击任意分段文字即可直接改错字。每次转写都会自动归档到右上角「历史记录」，点击「清空画布」仅清空当前工作区，不会删除已归档的历史记录。
5. **离线文件与多格式导出**：直接把音视频文件拖进左侧转写区即可离线转写；点击底部「导出」可在内存中即时下载 **TXT / Markdown / SRT 字幕 / JSON**。

### 键盘快捷键

焦点不在输入框内时可用：

| 快捷键 | 功能 |
| --- | --- |
| `Space` / `Alt+R` | 开始转写 / 暂停 / 继续 |
| `Alt+M` | 随时开启或静音麦克风 |
| `Alt+S` | 随时开启或静音电脑音频 |
| `Ctrl+K` / `⌘+K` | 打开或关闭正文内查找 |
| `Alt+A` | 打开或关闭 AI 会议纪要抽屉 |
| `Alt+H` | 打开或关闭历史记录抽屉 |
| `Esc` | 逐层关闭弹窗、抽屉或查找条 |

## 录制电脑音频

电脑扬声器声音不会自动进入麦克风，需将系统声音路由到虚拟声卡并在 WhisprRT 的「电脑音频」中选中该设备。双音源同时开启时，WhisprRT 会根据双通道能量自动标注 **`[我]`**（麦克风）与 **`[对方]`**（电脑音频）。

### macOS

1. 安装 [BlackHole](https://github.com/ExistentialAudio/BlackHole) 并完成系统权限授权。
2. 打开「音频 MIDI 设置」，新建包含耳机/扬声器与 BlackHole 的「多输出设备」，并将系统声音输出切换到该多输出设备。
3. 在 WhisprRT 右侧「电脑音频」选择对应 BlackHole，「麦克风」选择真实麦克风，即可同时监听并双声道转写。

### Windows

安装 [VB-CABLE](https://vb-audio.com/Cable/) 等虚拟音频设备，将会议软件或系统输出路由至虚拟声卡，在 WhisprRT 的「电脑音频」中选择对应的 `CABLE Output` 即可；如需同时用耳机听声，按系统声音设置开启该设备侦听。

## AI 会议纪要（可选）

WhisprRT 支持对接本机运行的 [Ollama](https://ollama.com/)、[LM Studio](https://lmstudio.ai/)，也支持对接任意远程 / 自建 **OpenAI Chat Completions** 或 **Anthropic Messages** 兼容 AI 网关：

1. 如使用本地模型，先安装并启动 Ollama（示例：`ollama pull qwen2.5:7b`）或 LM Studio；如使用云端/自建网关，准备好 Base URL 与 API Key。
2. 在转写区顶部点击「AI 纪要」打开右侧抽屉，展开底部「AI 网关 / 接口配置」。
3. 选择接口协议格式（`OpenAI 兼容 (chat/completions)` 或 `Anthropic 兼容 (messages)`），也可一键点击「Ollama / LM Studio / Anthropic」快速填入，再点击「探测模型」自动发现可用模型并点选保存（保存后配置区自动收起）。
4. 选择「会议纪要」「要点速览」或「口语润色」，点击「生成纪要」即可流式实时生成（支持中途点击「停止」），生成完成后自动写入对应历史记录并在历史列表显示「AI 纪要」标识，支持随时回看、检索、复制或导出 `.md`。

## 模型、硬件与本机数据

### 可选模型与推理后端

| 模型 | 适用情况 |
| --- | --- |
| `large-v3-turbo` | 默认模型，综合精度与速度表现最佳，推荐 Apple Silicon 或独显设备 |
| `small` | 速度与精度均衡，适合普通 CPU 设备日常使用 |
| `base` | 较轻量，低配置设备适用 |
| `tiny` | 最快最轻，适合快速预览或低功耗设备 |

| 平台 | 推理后端 | 默认模型来源 |
| --- | --- | --- |
| Apple Silicon Mac | MLX（Apple GPU / Metal） | [`mlx-community/whisper-large-v3-turbo`](https://huggingface.co/mlx-community/whisper-large-v3-turbo) |
| Windows / Linux / Intel Mac | faster-whisper（优先 CUDA，无可用 GPU 时回退 CPU） | CTranslate2 格式权重（首次自动拉取） |

Windows 使用 NVIDIA GPU 需要兼容的驱动及 CUDA / cuDNN 运行库，详见 [faster-whisper GPU 文档](https://github.com/SYSTRAN/faster-whisper#gpu)。

### 本机存储位置与环境变量

| 路径 / 环境变量 | 说明 |
| --- | --- |
| `~/.whisprrt/whisprrt.db` | 本地 SQLite 历史会话与 AI 纪要库（可用 `WHISPRRT_DB_PATH` 自定义） |
| `~/.whisprrt/settings.json` | 本地用户偏好与 AI 接口配置，POSIX 权限 `0600`（可用 `WHISPRRT_SETTINGS_PATH` 自定义） |
| `WHISPRRT_HOST` / `WHISPRRT_PORT` | 自定义服务监听地址与端口（默认 `127.0.0.1` / `8000`） |
| `HF_ENDPOINT` / `HF_HUB_CACHE` / `HF_HUB_OFFLINE` | Hugging Face 镜像源、模型缓存目录与离线模式开关 |

## 常见问题

### 为什么看见临时文字后又发生变化？

浅色文字是尚未确认的流式候选结果，后续音频进入上下文后模型会修正它；点击「停止」或「暂停」后会完成当前句的最终确认。

### 为什么没有转写，或听不到电脑的声音？

先检查系统是否授予终端麦克风权限、右侧音频电平条是否有波动、以及麦克风/电脑音频开关是否处于开启状态；录制电脑音频时，还需确认播放应用已将声音输出至所选虚拟声卡（仅选中 BlackHole / VB-CABLE 不会自动接管系统输出）。

### 为什么转写会落后？

当推理速度慢于实时语速时页面会提示追赶进度。建议切换至 `small` / `base` 模型，或核对右侧「识别模型」下方显示的推理设备是否已命中 GPU。

### 为什么会出现广告或重复文字？

Whisper 在静音或弱信号下偶发幻觉输出。项目已内置 VAD 与中英文片尾幻觉及循环抑制，但无法 100% 覆盖全部边缘场景；重要记录建议在线校对并核验原音。

## 开发与测试

```text
app/
├── main.py                  # FastAPI 应用入口、/health 与 whisprrt CLI
├── config.py                # 全局配置与默认参数
├── models/schemas.py        # Pydantic 请求模型
├── api/endpoints/           # audio / sessions / summary / transcription / websocket
└── services/                # asr_backend / audio / settings / storage / streaming / summary / transcription / vad
templates/index.html         # 前端页面结构
static/                      # app.css / app.js / favicon.svg / 截图资源
tests/                       # Python 与前端单元测试（零外部测试框架依赖）
```

运行全量测试（前端测试需本机安装 Node.js）：

```bash
uv run python -m unittest discover -s tests -v
node --test tests/test_frontend_segments.js
```

## 贡献与开源协议

- 欢迎提交 Issue 与 Pull Request，贡献规范请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
- 各版本更新详情请查看 [CHANGELOG.md](CHANGELOG.md)。
- 本项目基于 [MIT License](LICENSE) 开源。
