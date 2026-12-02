"""
用户配置持久化与 AI 会议纪要 API 端点（支持 OpenAI / Anthropic 网关协议、模型探测与 SSE 流式生成）
"""
import asyncio
import json
import threading

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse

from app.models.schemas import (
    SettingsUpdateRequest,
    SummaryGenerateRequest,
    SummaryModelsRequest,
)
from app.services.settings import settings_service
from app.services.storage import storage_service
from app.services.summary import (
    API_FORMAT_LABELS,
    PRESET_LABELS,
    generate_summary,
    list_available_models,
    stream_summary,
)
from app.services.transcription import transcription_service

router = APIRouter()


@router.get('/settings')
def get_settings():
    """获取当前用户偏好（自动脱敏 API Key）"""
    return {
        "status": "success",
        "settings": settings_service.get_all(include_secrets=False),
        "presets": PRESET_LABELS,
        "api_formats": API_FORMAT_LABELS,
    }


@router.post('/settings')
def update_settings(request: SettingsUpdateRequest):
    """保存热词词典与 AI 网关接口设置"""
    try:
        llm_dict = request.llm.model_dump() if request.llm is not None else None
        updated = settings_service.update(hotwords=request.hotwords, llm=llm_dict)
        return {
            "status": "success",
            "message": "设置已保存到本机",
            "settings": updated,
        }
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})


async def _detect_models_impl(base_url=None, api_format=None, api_key=None):
    saved_full = settings_service.get_all(include_secrets=True)
    llm_cfg = saved_full["llm"]
    effective_url = (base_url or "").strip() or llm_cfg["base_url"]
    effective_format = (api_format or "").strip() or llm_cfg.get("api_format", "openai-chat")
    effective_key = (api_key or "").strip() or llm_cfg.get("api_key", "")
    try:
        models = await asyncio.to_thread(
            list_available_models,
            effective_url,
            api_key=effective_key,
            api_format=effective_format,
        )
        return {
            "status": "success",
            "base_url": effective_url,
            "api_format": effective_format,
            "models": models,
        }
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)})


@router.get('/summary/models')
async def detect_summary_models(base_url: str | None = None, api_format: str | None = None):
    """探测 AI 网关当前可用的模型列表（GET 兼容端点）"""
    return await _detect_models_impl(base_url=base_url, api_format=api_format)


@router.post('/summary/models')
async def detect_summary_models_post(request: SummaryModelsRequest):
    """探测 AI 网关当前可用的模型列表（POST，支持安全携带未保存的 API Key 与协议格式）"""
    return await _detect_models_impl(
        base_url=request.base_url,
        api_format=request.api_format,
        api_key=request.api_key,
    )


def _resolve_summary_inputs(request: SummaryGenerateRequest):
    saved_full = settings_service.get_all(include_secrets=True)
    llm_cfg = saved_full["llm"]

    base_url = (request.base_url or "").strip() or llm_cfg["base_url"]
    api_format = (request.api_format or "").strip() or llm_cfg.get("api_format", "openai-chat")
    model = (request.model or "").strip() or llm_cfg["model"]
    api_key = (request.api_key or "").strip() or llm_cfg.get("api_key", "")
    preset = request.preset or llm_cfg.get("preset", "meeting")

    target_session_id = request.session_id if request.session_id is not None else transcription_service.current_session_id
    if request.session_id is not None:
        session = storage_service.get_session(int(request.session_id))
        if session is None:
            return None, JSONResponse(status_code=404, content={"status": "error", "message": "未找到对应的历史记录"})
        segments = session["segments"]
    else:
        segments = list(transcription_service.transcript)

    if not segments:
        return None, JSONResponse(status_code=400, content={"status": "error", "message": "当前没有可整理的转写文字"})

    return {
        "segments": segments,
        "base_url": base_url,
        "api_format": api_format,
        "model": model,
        "api_key": api_key,
        "preset": preset,
        "session_id": target_session_id,
    }, None


@router.post('/summary/generate')
async def generate_meeting_summary(request: SummaryGenerateRequest):
    """调用 OpenAI / Anthropic 兼容 AI 网关一键生成会议纪要（非流式）"""
    resolved, err_resp = _resolve_summary_inputs(request)
    if err_resp is not None:
        return err_resp

    try:
        summary = await asyncio.to_thread(
            generate_summary,
            resolved["segments"],
            base_url=resolved["base_url"],
            model=resolved["model"],
            api_key=resolved["api_key"],
            preset=resolved["preset"],
            api_format=resolved["api_format"],
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)})

    summaries_map = {resolved["preset"]: summary}
    if resolved["session_id"] is not None:
        storage_service.update_session_summary(
            resolved["session_id"], summary, preset=resolved["preset"]
        )
        saved_session = storage_service.get_session(resolved["session_id"])
        if saved_session and isinstance(saved_session.get("summaries"), dict):
            summaries_map = saved_session["summaries"]

    return {
        "status": "success",
        "summary": summary,
        "summaries": summaries_map,
        "preset": resolved["preset"],
        "api_format": resolved["api_format"],
        "model": resolved["model"],
        "session_id": resolved["session_id"],
    }


def _sse_event(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post('/summary/stream')
async def stream_meeting_summary(request: SummaryGenerateRequest):
    """以 SSE 实时流式输出 AI 会议纪要，完成后自动保存至本地 SQLite 会话"""
    resolved, err_resp = _resolve_summary_inputs(request)
    if err_resp is not None:
        return err_resp

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    stop_event = threading.Event()

    def _producer():
        chunks = []
        try:
            for piece in stream_summary(
                resolved["segments"],
                base_url=resolved["base_url"],
                model=resolved["model"],
                api_key=resolved["api_key"],
                preset=resolved["preset"],
                api_format=resolved["api_format"],
            ):
                if stop_event.is_set():
                    return
                chunks.append(piece)
                loop.call_soon_threadsafe(queue.put_nowait, ("delta", piece))
            if stop_event.is_set():
                return
            full_summary = "".join(chunks).strip()
            summaries_map = {resolved["preset"]: full_summary} if full_summary else {}
            if resolved["session_id"] is not None and full_summary:
                storage_service.update_session_summary(
                    resolved["session_id"], full_summary, preset=resolved["preset"]
                )
                saved_session = storage_service.get_session(resolved["session_id"])
                if saved_session and isinstance(saved_session.get("summaries"), dict):
                    summaries_map = saved_session["summaries"]
            loop.call_soon_threadsafe(queue.put_nowait, ("done", (full_summary, summaries_map)))
        except Exception as exc:
            if not stop_event.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, ("error", str(exc)))

    threading.Thread(target=_producer, daemon=True).start()

    async def _event_generator():
        try:
            while True:
                kind, value = await queue.get()
                if kind == "delta":
                    yield _sse_event("delta", {"delta": value})
                elif kind == "done":
                    full_summary, summaries_map = value
                    yield _sse_event("done", {
                        "summary": full_summary,
                        "summaries": summaries_map,
                        "preset": resolved["preset"],
                        "api_format": resolved["api_format"],
                        "model": resolved["model"],
                        "session_id": resolved["session_id"],
                    })
                    break
                elif kind == "error":
                    yield _sse_event("error", {"message": value})
                    break
        finally:
            stop_event.set()

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
