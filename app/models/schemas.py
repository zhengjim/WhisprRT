"""
Pydantic 模型定义
"""
from pydantic import BaseModel


class ModelRequest(BaseModel):
    """模型选择请求"""
    model: str


class LanguageRequest(BaseModel):
    """语言选择请求"""
    language: str


class TimestampRequest(BaseModel):
    """时间戳显示设置请求"""
    show_timestamp: bool


class DisplayModeRequest(BaseModel):
    """显示模式切换请求"""
    mode: str


class DeviceRequest(BaseModel):
    """音频设备选择请求"""
    device_id: str


class AudioSourcesRequest(BaseModel):
    """实时音频源开关请求（支持录音中随时切换）"""
    mic_enabled: bool | None = None
    system_enabled: bool | None = None


class SessionTitleRequest(BaseModel):
    """修改会话标题请求"""
    title: str


class SegmentTextRequest(BaseModel):
    """修改段落文本请求"""
    text: str


class LlmSettingsPayload(BaseModel):
    """AI 网关 / 纪要接口配置"""
    base_url: str | None = None
    api_format: str | None = None
    model: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    preset: str | None = None


class SettingsUpdateRequest(BaseModel):
    """用户持久化配置更新请求"""
    hotwords: str | None = None
    llm: LlmSettingsPayload | None = None


class SummaryModelsRequest(BaseModel):
    """探测 AI 网关可用模型列表请求"""
    base_url: str | None = None
    api_format: str | None = None
    api_key: str | None = None


class SummaryGenerateRequest(BaseModel):
    """生成会议纪要请求"""
    session_id: int | None = None
    preset: str | None = None
    base_url: str | None = None
    api_format: str | None = None
    model: str | None = None
    api_key: str | None = None
