# WhisprRT

简体中文 | [English](README_EN.md)

**本地实时语音转写与会议纪要工作台。** 在浏览器里记录麦克风和电脑播放的声音，适合会议、课程、访谈和日常语音笔记。

WhisprRT 使用 Whisper 模型在本机进行推理，网页通过本地服务接收转写结果。首次使用模型时需要下载权重；依赖和所需模型准备好之后，可以**完全离线**转写，并可对接本机 Ollama / LM Studio 一键生成会议纪要。

![WhisprRT 桌面界面](static/screenshot.jpg)

## 功能

- **实时转写、暂停续写与随时静音**：边听边显示文字；浅色文字是暂时结果，确认后会进入正文；录音中途支持**暂停 / 继续**，并可随时单独开启或静音**麦克风**与**电脑音频**而不中断当前会话。
- **双音源与自动说话人标注**：选择麦克风并可同时接入电脑音频回环设备；双音源开启时基于通道能量自动标注 **`[我]` / `[对方]`**，并提供实时音频电平条、设备热刷新与非 16kHz 硬件自动重采样。
- **离线音视频文件转写**：支持点击导入或直接拖入 `.mp3` / `.wav` / `.m4a` / `.mp4` / `.flac` / `.ogg` / `.webm` 等文件进行本地离线转写，并实时展示进度。
- **专业热词定制与偏好记忆**：支持填写专业术语、产品名或人名作为识别提示词；模型、语言、热词与 AI 接口配置自动持久化在本机 `~/.whisprrt/settings.json`（权限 `0600`）。
- **本地 AI 会议纪要**：内置「会议纪要 / 要点速览 / 口语润色」三种模板，零额外依赖对接本机 **Ollama / LM Studio** 或任意 OpenAI 兼容接口，支持**一键探测本机模型**与 **SSE 实时流式输出**，生成结果自动随历史记录存档并导出 Markdown。
- **正文内查找、深色模式与快捷键**：支持 `Ctrl/⌘ + K` 在长会议记录中即时检索高亮与跳转、一键切换护眼深色模式，以及 `Space` / `Alt+M` / `Alt+S` 等高效键盘快捷键。
- **CLI 离线批处理与健康检查**：除了浏览器工作台，还支持 `whisprrt transcribe <音视频文件> -f srt -o out.srt` 直接从终端离线转写导出，并提供 `GET /health` 探活端点。
- **本地历史库、在线校对与多格式导出**：每次转写自动归档至本地 SQLite 数据库（`~/.whisprrt/whisprrt.db`），支持全文检索、重命名、点击段落文字在线改错字，以及内存流导出 **TXT / Markdown / SRT 字幕 / JSON**。
- **本地推理、后台预热与缓存管理**：Apple Silicon 使用 MLX；其他平台使用 faster-whisper，并根据可用硬件选择设备。支持后台预热模型，并可在界面直接查看各模型本地缓存大小、一键清理闲置权重。
- **多语种幻觉抑制**：结合语音活动检测、重叠音频窗口，以及针对中英文已知片尾字幕幻觉和异常连续重复的过滤机制。

识别延迟和准确度会受到模型、硬件、音源和背景噪声影响。Whisper 并非原生逐字流式模型，临时结果可能变化，最终结果也可能有错字或漏字。

## 快速开始

### 环境要求

- macOS、Windows 或 Linux，Python **3.13 或更高版本**。
- 推荐使用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 管理 Python 环境和依赖。
- 可用的麦克风或音频输入设备；使用电脑音频还需要配置虚拟音频设备。
- Apple Silicon Mac 请使用原生 arm64 Python，以便使用 MLX 和 Apple GPU。
- 安装依赖和首次加载每个模型通常需要联网，并预留下载空间。

### 安装与启动

在终端运行：

```bash
git clone https://github.com/zhengjim/WhisprRT.git
cd WhisprRT
uv sync
uv run whisprrt --open
```

浏览器会自动打开 **http://127.0.0.1:8000**（也可以通过 `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动）。服务启动后会在后台加载默认的 `large-v3-turbo` 模型，网页右上与模型区会实时显示加载进度，就绪后即可点击「开始转写」；按 `Ctrl+C` 停止服务。

常用命令行参数：

```bash
# 指定端口、默认模型或国内 Hugging Face 镜像
uv run whisprrt --port 8000 --model small --hf-mirror https://hf-mirror.com --open

# 命令行直接离线转写本地音视频文件（支持 txt / md / srt / json）
uv run whisprrt transcribe meeting.mp4 --model small -f srt -o meeting.srt
```

默认只监听本机 `127.0.0.1:8000`，避免局域网设备未授权访问麦克风或转写记录；如需局域网访问，可显式传入 `--host 0.0.0.0`（或设置环境变量 `WHISPRRT_HOST` / `WHISPRRT_PORT`）。

### 提前下载模型与离线使用

Git 仓库不包含模型权重。首次启动或切换到尚未缓存的模型时，程序会尝试从 Hugging Face 下载，终端会显示提示；网络不可用或无法访问仓库时，下载会失败，服务启动也可能无法完成。使用前可以先联网运行 `uv sync`，再按平台预下载默认模型：

**Apple Silicon Mac（MLX）：**

```bash
uv run python -c "from huggingface_hub import snapshot_download; print(snapshot_download('mlx-community/whisper-large-v3-turbo'))"
```

**Windows、Linux 和 Intel Mac（faster-whisper）：**

```bash
uv run python -c "from faster_whisper.utils import download_model; print(download_model('large-v3-turbo'))"
```

命令完成后会输出模型缓存路径。默认存放位置由 Hugging Face 缓存配置决定；使用其他模型时，还需分别准备其对应权重。下载完成后，可以在目标电脑上验证离线加载：

```bash
# macOS / Linux；--no-sync 使用已经安装好的依赖
HF_HUB_OFFLINE=1 uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Windows PowerShell
$env:HF_HUB_OFFLINE = "1"
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
# 停止服务后，恢复按需下载
Remove-Item Env:HF_HUB_OFFLINE
```

如果目标电脑从未联网，可以在有网的电脑上预先下载**目标平台所需后端格式**的模型，再转移完整的 Hugging Face Hub 缓存。推荐在下载前通过 `HF_HUB_CACHE` 指定一个单独目录，在目标电脑启动服务前将该变量指向复制后的目录。复制时要保留缓存结构及其符号链接，或复制链接所指向的文件；只复制命令输出的 `snapshots` 子目录可能不完整。目标电脑还需要事先安装与其操作系统和 Python 版本匹配的项目依赖。MLX 和 faster-whisper 的模型格式不同，不能互相替代。

例如，在项目目录中指定缓存目录（预下载和启动时都要设置）：

```bash
# macOS / Linux
export HF_HUB_CACHE="$PWD/model-cache"
```

```powershell
# Windows PowerShell
$env:HF_HUB_CACHE = Join-Path (Get-Location) "model-cache"
```

下载失败时，请检查网络、Hugging Face 的访问权限、磁盘空间和终端中的原始错误信息。如果已有缓存仍无法离线启动，检查运行服务时的缓存路径是否与下载时一致、缓存是否完整。

## 开始转写

1. 在右侧选择**麦克风**。只记录麦克风时，将「电脑音频」设为「关闭」。
2. 如需记录电脑播放的声音，先配置系统音频路由，再在「电脑音频」中选择对应的回环设备。
3. 选择模型与语言，点击「开始转写」。语言选项为中文、英文和自动检测。
4. 按需要切换「分段 / 连续」和时间戳。浅色的实时文字可能被后续识别修正。
5. 点击「停止」，等待页面完成最后一段，再复制或选择格式（TXT / Markdown / SRT / JSON）点击「导出」。

开始新的转写会清空当前转写记录；有需要保留的内容，请先导出。页面会在当前浏览器的本地存储中保留转写文本及界面偏好，但清除浏览器数据等操作可能移除它。点击「导出」会由服务端在内存中即时生成带时间戳的文件并下载，不再覆盖项目工作目录。项目不提供原始音频录制或恢复功能。

## 录制电脑音频

电脑的扬声器输出不会自动进入麦克风。要转写视频、会议软件等电脑声音，需要将声音**送到虚拟音频设备**，并在 WhisprRT 中选择该设备。开启双音源后，WhisprRT 会混合转写并根据声道能量自动标注「我」（麦克风）与「对方」（电脑音频）。

### macOS

1. 安装 [BlackHole](https://github.com/ExistentialAudio/BlackHole)，按其说明完成系统授权。
2. 打开「音频 MIDI 设置」，创建包含扬声器或耳机和 BlackHole 的「多输出设备」，并将系统声音输出切换到该设备。这样可以同时监听和向 BlackHole 送音。
3. 在 WhisprRT 的「电脑音频」中选择相应的 BlackHole 设备，在「麦克风」中选择真实麦克风。
4. 播放声音并开始转写。若没有文字，检查系统输出是否确实包含所选 BlackHole，以及系统是否允许运行服务的终端访问麦克风。

### Windows

可使用 [VB-CABLE](https://vb-audio.com/Cable/) 等虚拟音频设备。按设备说明将需要转写的应用或系统输出路由到虚拟声卡，并在 WhisprRT 的「电脑音频」中选择相应的输入端。若还需通过耳机监听，请按虚拟声卡或 Windows 的设置说明配置监听；具体设备名称和路由方式依安装环境而定。

## 模型与设备

页面可选择以下模型。速度和精度是一般取舍，实际表现取决于语言、音频质量及硬件。

| 模型 | 适用情况 |
| --- | --- |
| `large-v3-turbo` | 默认模型，优先考虑识别效果，需要更强的硬件 |
| `small` | 在速度与精度之间折中 |
| `base` | 较轻量，适合资源有限的设备 |
| `tiny` | 最轻量，通常更快，但识别精度较低 |

| 平台 | 推理后端 | 默认 `large-v3-turbo` 模型 |
| --- | --- | --- |
| Apple Silicon Mac | MLX，使用 Apple GPU（Metal） | [`mlx-community/whisper-large-v3-turbo`](https://huggingface.co/mlx-community/whisper-large-v3-turbo) |
| Windows、Linux、Intel Mac 等 | faster-whisper；检测到可用 CUDA 时优先使用 GPU，否则使用 CPU | `large-v3-turbo`，由 faster-whisper 下载对应的 CTranslate2 格式权重 |

MLX 权重是社区转换的 Whisper 权重，并非 OpenAI 原始模型仓库；faster-whisper 同样使用转换后的模型格式。不同后端的缓存不能直接通用，切换模型或平台可能需要重新下载。页面「识别模型」下方会显示实际使用的后端和设备。

Windows 使用 NVIDIA GPU 需要兼容的驱动和 CUDA、cuDNN 运行库，具体要求请参考 [faster-whisper 的 GPU 安装说明](https://github.com/SYSTRAN/faster-whisper#gpu)。GPU 不可用时程序会尝试回退 CPU，速度取决于设备性能。

## 本地 AI 会议纪要（可选）

WhisprRT 支持在不上传数据到云端的前提下，直接调用本机运行的 [Ollama](https://ollama.com/) 或 [LM Studio](https://lmstudio.ai/)（亦兼容任意 OpenAI Chat Completions 接口）自动提炼会议纪要：

1. 安装并启动 Ollama，例如拉取中文表现优秀的本地模型：`ollama pull qwen2.5:7b`。
2. 在 WhisprRT 主界面点击顶部「AI 纪要」，展开底部的「本地 AI 接口配置」，可点击「填入 Ollama」或「填入 LM Studio」一键填入地址并保存。
3. 选择「会议纪要」「要点速览」或「口语润色」，点击「生成纪要」即可获得结构化 Markdown 纪要，结果会自动绑定到当前历史记录。

## 常见问题

### 为什么看见临时文字后又发生变化？

实时显示的是尚未确认的识别结果。后续音频可能帮助模型修正它；停止后请等待最后一段处理完成。系统会尽量保留已识别内容，但不能保证没有漏字或错字。

### 为什么没有转写，或听不到电脑的声音？

先检查麦克风权限、输入设备和音量；转写电脑声音时，还要检查播放应用的输出是否送到了所选回环设备。只选择 BlackHole 或 VB-CABLE 本身并不会自动把声音送进去。

### 为什么转写会落后？

模型推理跟不上输入时，页面可能提示正在追赶。可以尝试更小的模型，或检查页面显示的推理设备是否符合预期。停止时程序会继续处理已采集的待处理音频，等待时间取决于积压量和硬件。

### 为什么会出现广告或重复文字？

Whisper 有时会在静音、噪声或难以识别的音频上生成不存在的内容。项目对已知完整字幕和极端重复做了过滤，但过滤无法覆盖所有幻觉，也可能影响特殊情况下的真实重复；重要内容建议对照原始音频核验。

## 开发与测试

主要目录：

```text
app/                 FastAPI 路由、音频采集、流式引擎和转写服务
templates/index.html 网页结构
static/              页面样式（app.css）、前端交互脚本（app.js）和截图
tests/               后端、API 路由与前端单元测试
```

在项目根目录运行测试：

```bash
uv run python -m unittest discover -s tests -q
node --test tests/test_frontend_segments.js
```

前端测试需要本机安装 Node.js。以上测试主要覆盖转写窗口、音频设备选择、模型后端、停止收尾、配置持久化、AI 纪要与页面交互逻辑；真实录音效果仍需在目标设备上验证。

## 贡献与版本记录

- 欢迎提交 Issue 与 Pull Request，贡献流程请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
- 历史版本变更请查看 [CHANGELOG.md](CHANGELOG.md)。
- 本项目基于 [MIT License](LICENSE) 开源。
