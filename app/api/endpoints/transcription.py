"""
转写相关的API端点
"""
import asyncio
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from app.config import AVAILABLE_MODELS, EXPORT_FORMATS
from app.models.schemas import (
    DisplayModeRequest,
    LanguageRequest,
    ModelRequest,
    SegmentTextRequest,
    TimestampRequest,
)
from app.services.settings import settings_service
from app.services.transcription import transcription_service
from app.services.whisper import whisper_service

router = APIRouter()


@router.get('/models')
def get_models():
    """返回可用的模型列表及当前加载状态"""
    return {
        "models": AVAILABLE_MODELS,
        **whisper_service.get_status(),
    }


@router.get('/models/cache')
def get_models_cache():
    """扫描并返回各模型本地缓存状态与磁盘占用"""
    return {
        "status": "success",
        "backend": whisper_service.backend,
        "items": whisper_service.list_model_cache(),
    }


@router.delete('/models/cache/{model_name}')
def delete_model_cache(model_name: str):
    """清理指定未使用模型的本地缓存以释放磁盘空间"""
    try:
        result = whisper_service.delete_model_cache(model_name)
        return {
            "status": "success",
            "model": model_name,
            **result,
            "message": f"已清理模型 {model_name} 缓存（释放 {result['freed_human']}）"
            if result["deleted"] else f"模型 {model_name} 本地暂无缓存",
        }
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
    except RuntimeError as exc:
        return JSONResponse(status_code=409, content={"status": "error", "message": str(exc)})


@router.post('/change_model')
async def change_model(request: ModelRequest):
    """
    异步切换 Whisper 模型，避免阻塞事件循环并广播加载状态
    """
    model_name = request.model

    if model_name not in AVAILABLE_MODELS:
        return {"status": "error", "message": f"不支持的模型: {model_name}"}

    if transcription_service.running or transcription_service.file_transcribing:
        return {"status": "error", "message": "请先停止转写再切换模型"}

    if whisper_service.status == "loading":
        return {"status": "error", "message": "模型正在加载中，请等待当前加载完成"}

    await transcription_service.broadcast_to_websockets("model_status", {
        **whisper_service.get_status(),
        "status": "loading",
        "loading_model": model_name,
        "error": None,
    })

    try:
        await asyncio.to_thread(whisper_service.load_model, model_name)
        settings_service.update(model=model_name)
        status_payload = whisper_service.get_status()
        await transcription_service.broadcast_to_websockets("model_status", status_payload)
        return {
            "status": "success",
            "message": f"已切换到模型: {model_name}",
            **status_payload,
        }
    except Exception as e:
        status_payload = whisper_service.get_status()
        await transcription_service.broadcast_to_websockets("model_status", status_payload)
        return {
            "status": "error",
            "message": f"切换模型失败: {str(e)}",
            "current": whisper_service.model_name,
            **status_payload,
        }


@router.post('/change_language')
def change_language(request: LanguageRequest):
    """切换转写语言并持久化到本地配置"""
    result = transcription_service.set_language(request.language)
    if result.get("status") == "success":
        try:
            settings_service.update(language=request.language)
        except ValueError:
            pass
    return result


@router.post('/start')
def start_listening():
    """开始语音转写"""
    return transcription_service.start()


@router.post('/pause')
def pause_listening():
    """暂停语音转写并确认当前句"""
    return transcription_service.pause()


@router.post('/resume')
def resume_listening():
    """从暂停状态恢复语音转写"""
    return transcription_service.resume()


@router.post('/stop')
def stop_listening():
    """停止语音转写"""
    return transcription_service.stop()


@router.post('/clear')
def clear_transcription():
    """清空当前转写工作区"""
    return transcription_service.clear()


@router.patch('/segments/{segment_id}')
def edit_current_segment(segment_id: int, request: SegmentTextRequest):
    """在线编辑当前工作区中的某个段落"""
    result = transcription_service.update_segment_text(
        transcription_service.current_session_id,
        segment_id,
        request.text,
    )
    if result.get("status") != "success":
        return JSONResponse(status_code=400, content=result)
    return result


@router.post('/transcribe_file')
async def transcribe_file(
    request: Request,
    filename: str = Query(default="audio.wav"),
):
    """
    接收原始二进制音视频字节流并进行本地离线转写（无需 python-multipart）。
    """
    raw_name = request.headers.get("x-file-name") or filename
    decoded_name = unquote(raw_name)
    data = await request.body()
    result = await asyncio.to_thread(
        transcription_service.transcribe_audio_file,
        data,
        decoded_name,
    )
    if result.get("status") != "success":
        return JSONResponse(status_code=400, content=result)
    return result


@router.get('/save')
def save_transcription(
    format: str = Query(default="txt", alias="format"),
    session_id: Optional[int] = Query(default=None),
):
    """
    导出并下载转写结果（支持 txt / md / srt / json，可选导出指定历史会话）
    """
    if format.lower().strip() not in EXPORT_FORMATS:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": f"不支持的导出格式: {format}"},
        )
    result = transcription_service.export_transcript(format, session_id=session_id)
    if isinstance(result, tuple):
        content, media_type, filename = result
        return Response(
            content=content.encode("utf-8"),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    status_code = 404 if result.get("status") == "no_text" else 400
    return JSONResponse(status_code=status_code, content=result)


@router.post('/set_timestamp')
def set_timestamp_display(request: TimestampRequest):
    """设置时间戳显示"""
    return {"status": "success", "message": f"时间戳显示已设置为: {request.show_timestamp}"}


@router.post('/change_display_mode')
def change_display_mode(request: DisplayModeRequest):
    """切换显示模式"""
    return transcription_service.set_display_mode(request.mode)
