"""
历史会话管理相关的 API 端点
"""
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.models.schemas import SegmentTextRequest, SessionTitleRequest
from app.services.storage import storage_service
from app.services.transcription import transcription_service

router = APIRouter(prefix="/sessions")


@router.get("")
def list_sessions(
    q: str = Query(default="", description="按标题或正文搜索"),
    limit: int = Query(default=50, ge=1, le=200),
):
    """列出或搜索本地保存的转写历史会话"""
    return {
        "status": "success",
        "current_session_id": transcription_service.current_session_id,
        "sessions": storage_service.list_sessions(query=q, limit=limit),
    }


@router.get("/{session_id}")
def get_session(session_id: int):
    """获取单个历史会话详情"""
    session = storage_service.get_session(session_id)
    if session is None:
        return JSONResponse(status_code=404, content={"status": "error", "message": "未找到对应的历史记录"})
    return {"status": "success", "session": session}


@router.post("/{session_id}/load")
def load_session(session_id: int):
    """将指定历史会话载入当前工作区"""
    result = transcription_service.load_session(session_id)
    if result.get("status") != "success":
        code = 404 if "未找到" in result.get("message", "") else 400
        return JSONResponse(status_code=code, content=result)
    return result


@router.patch("/{session_id}")
def rename_session(session_id: int, request: SessionTitleRequest):
    """修改历史会话标题"""
    ok = storage_service.update_session_title(session_id, request.title)
    if not ok:
        return JSONResponse(status_code=404, content={"status": "error", "message": "未找到会话或标题无效"})
    if transcription_service.current_session_id == session_id:
        transcription_service.current_session_title = request.title.strip()[:120]
    return {"status": "success", "session_id": session_id, "title": request.title.strip()[:120]}


@router.patch("/{session_id}/segments/{segment_id}")
def edit_session_segment(session_id: int, segment_id: int, request: SegmentTextRequest):
    """在线编辑指定会话的单个转写段落"""
    result = transcription_service.update_segment_text(session_id, segment_id, request.text)
    if result.get("status") != "success":
        return JSONResponse(status_code=400, content=result)
    return result


@router.delete("/{session_id}")
def delete_session(session_id: int):
    """删除指定历史会话"""
    if transcription_service.running and transcription_service.current_session_id == session_id:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "请先停止当前录音后再删除正在录制的记录"},
        )
    ok = storage_service.delete_session(session_id)
    if not ok:
        return JSONResponse(status_code=404, content={"status": "error", "message": "未找到对应的历史记录"})
    if transcription_service.current_session_id == session_id:
        transcription_service.transcript = []
        transcription_service.partial_text = ""
        transcription_service.current_session_id = None
        transcription_service.current_session_title = ""
    return {"status": "success", "session_id": session_id}
