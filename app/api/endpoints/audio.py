"""
音频设备相关的API端点
"""
from fastapi import APIRouter
from app.models.schemas import AudioSourcesRequest, DeviceRequest
from app.services.audio import audio_service
from app.services.transcription import transcription_service

router = APIRouter()


@router.get('/audio_devices')
def get_audio_devices():
    """
    获取系统上所有可用的音频输入设备及当前开关状态
    """
    result = audio_service.get_devices()
    if isinstance(result, dict) and result.get("status") != "error":
        result["mic_enabled"] = transcription_service.mic_enabled
        result["system_audio_enabled"] = (
            transcription_service.system_audio_enabled and audio_service.system_device is not None
        )
    return result


@router.post('/refresh_audio_devices')
def refresh_audio_devices():
    """
    重新扫描系统音频输入设备（支持热插拔耳机/麦克风）
    """
    if transcription_service.running:
        return {"status": "error", "message": "请先停止转写再刷新音频设备"}
    result = audio_service.refresh_devices()
    if isinstance(result, dict) and result.get("status") != "error":
        result["mic_enabled"] = transcription_service.mic_enabled
        result["system_audio_enabled"] = (
            transcription_service.system_audio_enabled and audio_service.system_device is not None
        )
    return result


@router.post('/select_device')
def select_audio_device(request: DeviceRequest):
    """
    选择要使用的音频输入设备
    """
    if transcription_service.running:
        return {"status": "error", "message": "请先停止转写再切换音频设备"}

    return audio_service.select_device(request.device_id)


@router.post('/select_system_device')
def select_system_device(request: DeviceRequest):
    """
    选择电脑音频回环设备，device_id 为 off 时关闭
    """
    if transcription_service.running:
        return {"status": "error", "message": "请先停止转写再切换电脑音频"}

    result = audio_service.select_system_device(request.device_id)
    if result.get("status") == "success":
        transcription_service.set_audio_sources(
            system_enabled=(audio_service.system_device is not None)
        )
    return result


@router.post('/audio_sources')
def toggle_audio_sources(request: AudioSourcesRequest):
    """
    实时开启或静音麦克风 / 电脑音频（支持录音中随时切换，不中断当前会话）
    """
    return transcription_service.set_audio_sources(
        mic_enabled=request.mic_enabled,
        system_enabled=request.system_enabled,
    )
