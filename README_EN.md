# WhisprRT

[简体中文](README.md) | English

**Local real-time speech-to-text & meeting notes workbench.** Capture microphone and system audio right from your browser—built for meetings, lectures, interviews, and daily voice notes with full privacy.

WhisprRT runs Whisper locally on your machine (Apple Silicon via MLX, Windows/Linux/Intel Mac via `faster-whisper`). Once dependencies and weights are ready, transcription works **100% offline**, and you can optionally pair it with local **Ollama / LM Studio** to generate structured meeting summaries.

![WhisprRT Desktop UI](static/screenshot.jpg)

## Key Features

- **Real-time Streaming, Pause/Resume & Live Mute**: Live tentative captions refine into confirmed transcript segments. Pause/resume at any time and toggle microphone or system audio on/off mid-recording without interrupting the session.
- **Dual Audio Sources & Automatic Speaker Tagging**: Capture both your microphone and computer audio (via BlackHole / VB-CABLE) with energy-based `[我]` / `[对方]` speaker labels, real-time level meters, hot device refresh, and automatic non-16kHz resampling.
- **Offline Audio/Video File Transcription**: Drag-and-drop or import `.mp3`, `.wav`, `.m4a`, `.mp4`, `.flac`, `.ogg`, `.webm`, etc. with real-time progress reporting.
- **Custom Hotwords & Persistent Preferences**: Supply domain terms or names to guide Whisper recognition. Model, language, hotwords, and local AI settings persist in `~/.whisprrt/settings.json` (`0600` permissions).
- **Local AI Meeting Summaries (Streaming)**: Built-in templates (*Meeting Notes*, *Key Takeaways*, *Text Polish*) with zero-dependency SSE streaming and one-click model discovery for local **Ollama**, **LM Studio**, or any OpenAI-compatible endpoint.
- **In-Transcript Search, Dark Mode & Shortcuts**: Instant `Ctrl/⌘ + K` highlighted search & jump, light/dark theme toggle, and keyboard shortcuts (`Space`, `Alt+M`, `Alt+S`, `Alt+A`, `Alt+H`).
- **CLI Offline File Transcription & Health Check**: Run `whisprrt transcribe meeting.mp4 -f srt -o meeting.srt` directly from the terminal, plus `GET /health` for monitoring.
- **Local SQLite Archive, Inline Editing & Multi-format Export**: Automatic session archival in `~/.whisprrt/whisprrt.db` with full-text search, renaming, click-to-edit typo correction, and in-memory export to **TXT / Markdown / SRT / JSON**.
- **Background Model Warmup & Cache Manager**: Open the UI immediately while weights warm up in the background, inspect per-model disk usage, and clean unused local caches safely.
- **Multilingual Hallucination Suppression**: Combines VAD, overlapping sliding windows, and Chinese/English hallucination & runaway repetition filtering.

## Quick Start

### Requirements

- macOS, Windows, or Linux with **Python 3.13+**
- [uv](https://docs.astral.sh/uv/getting-started/installation/) recommended for environment management
- On Apple Silicon Mac, use native `arm64` Python for MLX Metal GPU acceleration

### Install & Run

```bash
git clone https://github.com/zhengjim/WhisprRT.git
cd WhisprRT
uv sync
uv run whisprrt --open
```

The app starts on `http://127.0.0.1:8000` by default (loopback-only for privacy). Common CLI flags:

```bash
uv run whisprrt --port 8000 --model small --hf-mirror https://hf-mirror.com --open

# Offline CLI transcription for local audio/video files (txt / md / srt / json)
uv run whisprrt transcribe meeting.mp4 --model small -f srt -o meeting.srt
```

To bind on a LAN interface explicitly, pass `--host 0.0.0.0` (or set `WHISPRRT_HOST` / `WHISPRRT_PORT`).

## Local AI Summaries (Optional)

1. Install [Ollama](https://ollama.com/) and pull a local model, e.g. `ollama pull qwen2.5:7b` (or run [LM Studio](https://lmstudio.ai/)).
2. Click **AI 纪要** in the transcript toolbar, expand **本地 AI 接口配置**, click **填入 Ollama** or **填入 LM Studio**, and save.
3. Choose a preset and click **生成纪要**. Summaries are persisted to the local SQLite database and can be copied or exported as Markdown.

## Development & Tests

```bash
uv run python -m unittest discover -s tests -v
node --test tests/test_frontend_segments.js
```

## Contributing & License

- See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines and [CHANGELOG.md](CHANGELOG.md) for release history.
- Released under the [MIT License](LICENSE).
