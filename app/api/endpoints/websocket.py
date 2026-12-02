"""
WebSocket相关的API端点
"""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.services.transcription import transcription_service
from app.services.whisper import whisper_service
from app.core.logging import logger

router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    处理WebSocket连接
    """
    await websocket.accept()
    transcription_service.connected_websockets.add(websocket)

    try:
        model_info = whisper_service.get_status()
        await websocket.send_json({
            "event": "status",
            "data": {
                'status': 'connected',
                'model': model_info['model'],
                'model_status': model_info['status'],
                'loading_model': model_info['loading_model'],
                'model_error': model_info['error'],
                'backend': model_info['backend'],
                'device': model_info['device'],
                'language': transcription_service.current_language,
                'running': transcription_service.running,
                'paused': transcription_service.paused,
                'stopping': transcription_service.stop_requested.is_set(),
                'file_transcribing': transcription_service.file_transcribing,
                'mic_enabled': transcription_service.mic_enabled,
                'system_audio_enabled': transcription_service.system_audio_enabled,
                'elapsed_seconds': transcription_service._current_duration_seconds(),
                'session_id': transcription_service.current_session_id,
                'session_title': transcription_service.current_session_title,
            }
        })
        if transcription_service.running or transcription_service.transcript:
            snapshot_summary = ""
            snapshot_summaries = {}
            if transcription_service.storage is not None and transcription_service.current_session_id is not None:
                saved = transcription_service.storage.get_session(transcription_service.current_session_id)
                if saved:
                    snapshot_summary = saved.get("summary", "")
                    snapshot_summaries = saved.get("summaries") or {}
            await websocket.send_json({
                "event": "transcript_snapshot",
                "data": {
                    "transcript": list(transcription_service.transcript),
                    "partial": transcription_service.partial_text,
                    "session_id": transcription_service.current_session_id,
                    "session_title": transcription_service.current_session_title,
                    "summary": snapshot_summary,
                    "summaries": snapshot_summaries,
                },
            })
        # 保持连接
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        logger.info("客户端已断开连接")
    finally:
        transcription_service.connected_websockets.discard(websocket)
