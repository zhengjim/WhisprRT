"""
应用入口模块
"""
import argparse
import asyncio
import os
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.router import api_router
from app.config import AVAILABLE_MODELS, DEFAULT_MODEL, EXPORT_FORMATS, HOST, PORT
from app.core.logging import logger
from app.services.settings import settings_service
from app.services.transcription import transcription_service
from app.services.whisper import whisper_service

APP_VERSION = "0.5.0"
BASE_DIR = Path(__file__).resolve().parent.parent


def _apply_saved_preferences():
    """启动时应用上次保存的模型与语言偏好（CLI 显式参数优先）。"""
    saved = settings_service.get_all(include_secrets=False)
    if saved.get("language"):
        transcription_service.set_language(saved["language"])
    if saved.get("model") in AVAILABLE_MODELS and whisper_service.status == "idle":
        whisper_service.model_name = saved["model"]


_apply_saved_preferences()


async def _preload_default_model():
    """后台异步预热默认模型，不阻塞 Web 服务启动。"""
    if whisper_service.is_ready:
        return
    model_name = whisper_service.model_name or DEFAULT_MODEL
    await transcription_service.broadcast_to_websockets("model_status", {
        **whisper_service.get_status(),
        "status": "loading",
        "loading_model": model_name,
        "error": None,
    })
    try:
        await asyncio.to_thread(whisper_service.load_model, model_name)
    except Exception as exc:
        logger.error("默认模型加载失败: %s", exc)
    finally:
        await transcription_service.broadcast_to_websockets("model_status", whisper_service.get_status())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """管理应用生命周期：绑定事件循环、后台加载模型、退出时优雅停止录音。"""
    transcription_service.set_event_loop(asyncio.get_running_loop())
    preload_task = None
    if os.getenv("WHISPRRT_SKIP_PRELOAD", "").lower() not in ("1", "true", "yes"):
        preload_task = asyncio.create_task(_preload_default_model())
    try:
        yield
    finally:
        if preload_task is not None and not preload_task.done():
            preload_task.cancel()
        transcription_service.shutdown()


# 创建 FastAPI 应用
app = FastAPI(title="WhisprRT · 实时语音转写", lifespan=lifespan)

# 挂载静态文件（基于项目根目录定位，避免受当前工作目录影响）
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# 设置模板
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# 注册 API 路由
api_router_registered = app.include_router(api_router)


@app.get('/', response_class=HTMLResponse)
async def index(request: Request):
    """渲染主页"""
    return templates.TemplateResponse(request, "index.html")


@app.get('/favicon.ico', include_in_schema=False)
async def favicon():
    """返回品牌 SVG 图标，避免浏览器请求 /favicon.ico 404"""
    return FileResponse(str(BASE_DIR / "static" / "favicon.svg"), media_type="image/svg+xml")


@app.get('/health')
def health_check():
    """服务健康检查端点（供桌面启动脚本、Docker 或进程监控探活）"""
    model_info = whisper_service.get_status()
    return {
        "status": "ok",
        "version": APP_VERSION,
        "model": model_info.get("model"),
        "model_status": model_info.get("status"),
        "backend": model_info.get("backend"),
        "device": model_info.get("device"),
    }


def _open_browser_later(url: str, delay: float = 0.8):
    def _worker():
        time.sleep(delay)
        webbrowser.open(url)
    threading.Thread(target=_worker, daemon=True).start()


def _run_cli_transcribe(argv):
    """命令行离线转写音视频文件：whisprrt transcribe <file> [options]"""
    parser = argparse.ArgumentParser(
        prog="whisprrt transcribe",
        description="本地离线转写音视频文件并导出为 TXT / Markdown / SRT / JSON",
    )
    parser.add_argument("file", help="要转写的音视频文件路径（mp3/wav/m4a/mp4/flac/ogg/webm 等）")
    parser.add_argument(
        "--model",
        choices=list(AVAILABLE_MODELS.keys()),
        default=None,
        help="指定使用的 Whisper 模型（默认使用本机保存或默认模型）",
    )
    parser.add_argument(
        "--language",
        choices=["zh", "en", "auto"],
        default=None,
        help="识别语言（zh / en / auto）",
    )
    parser.add_argument(
        "-f", "--format",
        choices=list(EXPORT_FORMATS),
        default="txt",
        help="导出格式：txt / md / srt / json（默认 txt）",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="输出文件路径（不指定时直接打印到标准输出）",
    )
    parser.add_argument(
        "--hotwords",
        default=None,
        help="临时指定专业术语或人名（逗号分隔）",
    )
    parser.add_argument(
        "--hf-mirror",
        default=None,
        help="Hugging Face 镜像地址，例如 https://hf-mirror.com",
    )
    args = parser.parse_args(argv)

    media_path = Path(args.file).expanduser()
    if not media_path.is_file():
        print(f"错误：找不到文件 {media_path}", file=sys.stderr)
        return 1

    if args.hf_mirror:
        os.environ["HF_ENDPOINT"] = args.hf_mirror
    if args.language:
        transcription_service.set_language(args.language)
    if args.hotwords is not None:
        settings_service.update(hotwords=args.hotwords)

    model_name = args.model or whisper_service.model_name or DEFAULT_MODEL
    print(f"正在准备模型 {model_name}...", file=sys.stderr)
    whisper_service.load_model(model_name)

    print(f"正在本地离线转写：{media_path.name}...", file=sys.stderr)
    result = transcription_service.transcribe_audio_file(media_path.read_bytes(), media_path.name)
    if result.get("status") != "success":
        print(f"转写失败：{result.get('message', '未知错误')}", file=sys.stderr)
        return 1

    exported = transcription_service.export_transcript(args.format, session_id=result.get("session_id"))
    if isinstance(exported, dict):
        print(f"导出失败：{exported.get('message', '未知错误')}", file=sys.stderr)
        return 1

    content, _, _ = exported
    if args.output:
        out_path = Path(args.output).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"已完成！共 {result.get('segments', 0)} 段，已保存至 {out_path}", file=sys.stderr)
    else:
        sys.stdout.write(content)
    return 0


def cli(argv=None):
    """WhisprRT 命令行启动入口（支持 Web 工作台启动与 transcribe 离线文件转写子命令）。"""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "transcribe":
        code = _run_cli_transcribe(raw_argv[1:])
        if code:
            raise SystemExit(code)
        return

    parser = argparse.ArgumentParser(
        prog="whisprrt",
        description="WhisprRT - 本地实时语音转写与会议纪要工具（另支持 `whisprrt transcribe <文件>` 离线转写）",
    )
    parser.add_argument("--version", action="version", version=f"WhisprRT {APP_VERSION}")
    parser.add_argument("--host", default=HOST, help=f"监听地址（默认 {HOST}，仅本机可访问）")
    parser.add_argument("--port", type=int, default=PORT, help=f"监听端口（默认 {PORT}）")
    parser.add_argument(
        "--model",
        choices=list(AVAILABLE_MODELS.keys()),
        default=None,
        help="启动时预加载的模型名称",
    )
    parser.add_argument(
        "--language",
        choices=["zh", "en", "auto"],
        default=None,
        help="默认识别语言（zh / en / auto）",
    )
    parser.add_argument(
        "--hf-mirror",
        default=None,
        help="Hugging Face 镜像地址，例如 https://hf-mirror.com",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="启动后自动在浏览器中打开页面",
    )
    args = parser.parse_args(raw_argv)

    if args.hf_mirror:
        os.environ["HF_ENDPOINT"] = args.hf_mirror
        logger.info("已设置 Hugging Face 镜像: %s", args.hf_mirror)
    if args.model:
        whisper_service.model_name = args.model
    if args.language:
        transcription_service.set_language(args.language)

    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{display_host}:{args.port}"
    logger.info("启动 WhisprRT 服务: %s", url)
    if args.open:
        _open_browser_later(url)
    try:
        uvicorn.run(app, host=args.host, port=args.port)
    except Exception as e:
        logger.error(f"服务器启动失败: {str(e)}")


if __name__ == '__main__':
    cli()
