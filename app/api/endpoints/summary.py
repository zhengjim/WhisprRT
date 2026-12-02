"""
用户配置持久化与本地 AI 会议纪要 API 端点
"""
import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.models.schemas import SettingsUpdateRequest, SummaryGenerateRequest
from app.services.settings import settings_service
from app.services.storage import storage_service
from app.services.summary import PRESET_LABELS, generate_summary
from app.services.transcription import transcription_service

router = APIRouter()


@router.get('/settings')
def get_settings():
    """获取当前用户偏好（自动脱敏 API Key）"""
    return {
        "status": "success",
        "settings": settings_service.get_all(include_secrets=False),
        "presets": PRESET_LABELS,
    }


@router.post('/settings')
def update_settings(request: SettingsUpdateRequest):
    """保存热词词典与本地 AI 纪要接口设置"""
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


@router.post('/summary/generate')
async def generate_meeting_summary(request: SummaryGenerateRequest):
    """调用本地 Ollama / LM Studio 或 OpenAI 兼容接口一键生成会议纪要"""
    saved_full = settings_service.get_all(include_secrets=True)
    llm_cfg = saved_full["llm"]

    base_url = (request.base_url or "").strip() or llm_cfg["base_url"]
    model = (request.model or "").strip() or llm_cfg["model"]
    api_key = (request.api_key or "").strip() or llm_cfg.get("api_key", "")
    preset = request.preset or llm_cfg.get("preset", "meeting")

    target_session_id = request.session_id if request.session_id is not None else transcription_service.current_session_id
    segments = None
    if request.session_id is not None:
        session = storage_service.get_session(int(request.session_id))
        if session is None:
            return JSONResponse(status_code=404, content={"status": "error", "message": "未找到对应的历史记录"})
        segments = session["segments"]
    else:
        segments = list(transcription_service.transcript)

    if not segments:
        return JSONResponse(status_code=400, content={"status": "error", "message": "当前没有可整理的转写文字"})

    try:
        summary = await asyncio.to_thread(
            generate_summary,
            segments,
            base_url=base_url,
            model=model,
            api_key=api_key,
            preset=preset,
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)})

    if target_session_id is not None:
        storage_service.update_session_summary(target_session_id, summary)

    return {
        "status": "success",
        "summary": summary,
        "preset": preset,
        "model": model,
        "session_id": target_session_id,
    }
